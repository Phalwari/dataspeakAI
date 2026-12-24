"""Microsoft Teams Bot Framework Adapter for DataSpeakAI (SI-4.1-B-T01..T03).

Covers:
- Bot Framework JWKS Bearer JWT verification (signature, exp, aud == bot_app_id, issuer)
  with injectable jwks_loader for $0 offline CI testing
- Adaptive Card v1.5 formatters for BI answers, SavedAnalysis digests, AlertRule anomalies,
  and HITL approvals / escalations
- Adaptive Card Invoke actions (approve_action, reject_action, claim_escalation, reply_escalation)
- Explicit ChannelUserBinding + verified-email auto-binding with RBAC/RLS parity
"""

from __future__ import annotations

import json
import logging
import urllib.request
from typing import Any, Callable, Dict, List, Optional

import jwt
from jwt.algorithms import RSAAlgorithm
from sqlalchemy.orm import Session

import models
from services.action_engine import GovernedActionEngine
from services.channels.base import (
    ChannelError,
    claim_or_reply_escalation,
    decrypt_channel_secret,
    ensure_channels_enabled_and_tenant_active,
    mask_text,
    resolve_bound_user,
    resolve_channel_approval,
    run_governed_channel_bi,
)

logger = logging.getLogger(__name__)

BOT_FRAMEWORK_JWKS_URL = "https://login.botframework.com/v1/.well-known/keys"
_ALLOWED_ISSUER_PREFIXES = (
    "https://api.botframework.com",
    "https://sts.windows.net/",
    "https://login.microsoftonline.com/",
)

JwksLoader = Callable[[], Dict[str, Any]]
TeamsTransport = Callable[[str, Dict[str, Any], Optional[str]], Dict[str, Any]]

_teams_jwks_loader: Optional[JwksLoader] = None
_teams_transport: Optional[TeamsTransport] = None


def set_teams_jwks_loader(loader: Optional[JwksLoader]) -> None:
    global _teams_jwks_loader
    _teams_jwks_loader = loader


def reset_teams_jwks_loader() -> None:
    global _teams_jwks_loader
    _teams_jwks_loader = None


def set_teams_transport(transport: Optional[TeamsTransport]) -> None:
    global _teams_transport
    _teams_transport = transport


def reset_teams_transport() -> None:
    global _teams_transport
    _teams_transport = None


def _default_jwks_loader() -> Dict[str, Any]:
    from services.oidc_service import validate_fetch_url

    safe_url = validate_fetch_url(BOT_FRAMEWORK_JWKS_URL)
    req = urllib.request.Request(safe_url, method="GET")
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _default_teams_transport(url: str, payload: Dict[str, Any], bot_token: Optional[str]) -> Dict[str, Any]:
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


def _find_signing_key(jwks: Dict[str, Any], kid: Optional[str]) -> Any:
    keys = jwks.get("keys") or []
    for jwk in keys:
        if kid and jwk.get("kid") != kid:
            continue
        kty = jwk.get("kty")
        if kty == "RSA":
            return RSAAlgorithm.from_jwk(json.dumps(jwk))
        if kty == "oct" and jwk.get("k"):
            return jwk["k"]
    return None


def verify_teams_bearer_token(
    auth_header: Optional[str],
    expected_app_id: Optional[str],
    *,
    jwks_loader: Optional[JwksLoader] = None,
    leeway_seconds: int = 60,
) -> Dict[str, Any]:
    """Verify Microsoft Teams Bot Framework Bearer JWT against JWKS."""
    if not auth_header or not auth_header.strip().lower().startswith("bearer "):
        raise ChannelError(401, "missing_teams_jwt", "Missing Bot Framework Bearer token.")
    if not expected_app_id:
        raise ChannelError(401, "missing_bot_app_id", "Teams bot_app_id is not configured.")

    token = auth_header.strip()[7:].strip()
    if not token:
        raise ChannelError(401, "missing_teams_jwt", "Empty Bot Framework Bearer token.")

    try:
        unverified_header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise ChannelError(401, "invalid_teams_jwt", f"Malformed JWT header: {exc}") from exc

    alg = str(unverified_header.get("alg") or "")
    if alg not in ("RS256", "HS256"):
        raise ChannelError(401, "invalid_teams_jwt", f"Unsupported JWT algorithm: {alg}")

    loader = jwks_loader or _teams_jwks_loader or _default_jwks_loader
    try:
        jwks = loader()
    except Exception as exc:
        raise ChannelError(401, "jwks_unavailable", f"Failed to load Bot Framework JWKS: {exc}") from exc

    signing_key = _find_signing_key(jwks, unverified_header.get("kid"))
    if signing_key is None:
        raise ChannelError(401, "unknown_jwt_kid", "Signing key ID not found in JWKS.")

    try:
        claims = jwt.decode(
            token,
            key=signing_key,
            algorithms=[alg],
            audience=expected_app_id,
            leeway=leeway_seconds,
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.InvalidTokenError as exc:
        raise ChannelError(401, "invalid_teams_jwt", f"Invalid Bot Framework JWT: {exc}") from exc

    issuer = str(claims.get("iss") or "")
    if not any(issuer.startswith(prefix) for prefix in _ALLOWED_ISSUER_PREFIXES):
        raise ChannelError(401, "invalid_teams_issuer", f"Untrusted Bot Framework issuer: {issuer}")

    return claims


def format_bi_adaptive_card(question: str, result: Dict[str, Any]) -> Dict[str, Any]:
    answer = mask_text(str(result.get("answer") or "No answer generated."))
    citations = result.get("citations") or []
    cite_lines = [
        str(c.get("filename") or c.get("source") or c.get("title"))
        for c in citations[:5]
        if c.get("filename") or c.get("source") or c.get("title")
    ]
    body: List[Dict[str, Any]] = [
        {"type": "TextBlock", "text": "DataSpeakAI — Governed BI", "weight": "Bolder", "size": "Medium"},
        {"type": "TextBlock", "text": f"Q: {mask_text(question)[:300]}", "isSubtle": True, "wrap": True},
        {"type": "TextBlock", "text": answer[:3000], "wrap": True},
    ]
    if cite_lines:
        body.append(
            {
                "type": "TextBlock",
                "text": f"Sources: {', '.join(cite_lines)}",
                "size": "Small",
                "isSubtle": True,
                "wrap": True,
            }
        )
    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": body,
    }


def format_digest_adaptive_card(analysis_title: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    summary = mask_text(str(snapshot.get("summary") or snapshot.get("completeness") or "Digest ready."))
    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [
            {"type": "TextBlock", "text": f"Scheduled Digest: {analysis_title}", "weight": "Bolder", "size": "Medium"},
            {"type": "TextBlock", "text": summary[:3000], "wrap": True},
        ],
    }


def format_alert_adaptive_card(rule_name: str, event: models.AlertEvent) -> Dict[str, Any]:
    summary = mask_text(str(event.summary or event.title or "Anomaly detected."))
    severity = (event.severity or "medium").upper()
    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [
            {"type": "TextBlock", "text": f"[{severity}] Alert: {rule_name}", "weight": "Bolder", "size": "Medium"},
            {"type": "TextBlock", "text": summary[:3000], "wrap": True},
        ],
    }


def format_hitl_adaptive_card(approval: models.ActionApprovalRequest) -> Dict[str, Any]:
    amount_text = f"${approval.amount_usd:,.2f}" if approval.amount_usd is not None else "n/a"
    actions: List[Dict[str, Any]] = [
        {
            "type": "Action.Execute",
            "title": "Approve",
            "verb": "approve_action",
            "data": {"approval_id": approval.id},
        },
        {
            "type": "Action.Execute",
            "title": "Reject",
            "verb": "reject_action",
            "data": {"approval_id": approval.id},
        },
    ]
    if approval.escalation_id:
        actions.append(
            {
                "type": "Action.Execute",
                "title": "Claim Escalation",
                "verb": "claim_escalation",
                "data": {"escalation_id": approval.escalation_id},
            }
        )
    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [
            {"type": "TextBlock", "text": f"Approval Required: {approval.action_name}", "weight": "Bolder"},
            {
                "type": "TextBlock",
                "text": f"Provider: {approval.provider} | Amount: {amount_text} | Channel: {approval.channel or 'unknown'}",
                "wrap": True,
            },
        ],
        "actions": actions,
    }


def _extract_teams_identity(activity: Dict[str, Any]) -> tuple[str, Optional[str]]:
    from_obj = activity.get("from") or {}
    ext_uid = str(from_obj.get("aadObjectId") or from_obj.get("id") or "").strip()
    verified_email = from_obj.get("email") or from_obj.get("userPrincipalName")
    return ext_uid, verified_email


def handle_teams_activity(
    db: Session,
    *,
    installation: models.ChannelInstallation,
    activity: Dict[str, Any],
    auth_header: Optional[str],
    jwks_loader: Optional[JwksLoader] = None,
    bi_runner: Optional[Callable[..., Dict[str, Any]]] = None,
    sql_override: Optional[str] = None,
    engine: Optional[GovernedActionEngine] = None,
) -> Dict[str, Any]:
    """Verify Teams Bot Framework JWT and handle message or Adaptive Card Invoke activity."""
    verify_teams_bearer_token(
        auth_header,
        installation.bot_app_id,
        jwks_loader=jwks_loader,
    )
    ensure_channels_enabled_and_tenant_active(db, installation.tenant_id)

    ext_uid, verified_email = _extract_teams_identity(activity)
    user = resolve_bound_user(
        db,
        installation=installation,
        external_user_id=ext_uid,
        verified_email=verified_email,
    )

    activity_type = str(activity.get("type") or "").lower()
    if activity_type == "invoke" and activity.get("name") == "adaptiveCard/action":
        value = activity.get("value") or {}
        action_obj = value.get("action") or {}
        verb = str(action_obj.get("verb") or "")
        data = action_obj.get("data") or {}

        if verb in ("approve_action", "reject_action"):
            decision = "approve" if verb == "approve_action" else "reject"
            approval_id = int(data.get("approval_id"))
            res = resolve_channel_approval(
                db,
                user=user,
                approval_id=approval_id,
                decision=decision,
                decision_reason=data.get("reason") or f"Resolved via Microsoft Teams by {user.email}",
                engine=engine,
            )
            card = {
                "type": "AdaptiveCard",
                "version": "1.5",
                "body": [
                    {
                        "type": "TextBlock",
                        "text": f"Action approval #{approval_id} {decision}d (status: {res.get('status')}).",
                        "wrap": True,
                    }
                ],
            }
            return {
                "statusCode": 200,
                "type": "application/vnd.microsoft.card.adaptive",
                "value": card,
                "result": res,
            }

        if verb in ("claim_escalation", "reply_escalation"):
            escalation_id = int(data.get("escalation_id"))
            esc_action = "claim" if verb == "claim_escalation" else "reply"
            res = claim_or_reply_escalation(
                db,
                user=user,
                escalation_id=escalation_id,
                action=esc_action,
                content=data.get("content"),
            )
            card = {
                "type": "AdaptiveCard",
                "version": "1.5",
                "body": [
                    {
                        "type": "TextBlock",
                        "text": f"Escalation #{escalation_id} {esc_action} processed (status: {res.get('status')}).",
                        "wrap": True,
                    }
                ],
            }
            return {
                "statusCode": 200,
                "type": "application/vnd.microsoft.card.adaptive",
                "value": card,
                "result": res,
            }

        raise ChannelError(400, "unsupported_invoke_verb", f"Unsupported Teams invoke verb: {verb}")

    question = str(activity.get("text") or "").strip()
    bi_res = run_governed_channel_bi(
        db,
        user=user,
        question=question,
        sql_override=sql_override,
        bi_runner=bi_runner,
    )
    card = format_bi_adaptive_card(question, bi_res)
    envelope = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": card,
            }
        ],
    }

    service_url = activity.get("serviceUrl") or installation.service_url
    conv_id = (activity.get("conversation") or {}).get("id")
    if _teams_transport is not None and service_url and conv_id:
        bot_token = decrypt_channel_secret(installation.encrypted_bot_token)
        try:
            _teams_transport(f"{service_url.rstrip('/')}/v3/conversations/{conv_id}/activities", envelope, bot_token)
        except Exception as exc:
            logger.warning("Teams outbound delivery failed: %s", exc)

    return {
        "ok": True,
        "user_id": user.id,
        "rls_enforced": bi_res.get("rls_enforced", True),
        "result": bi_res,
        "response": envelope,
    }
