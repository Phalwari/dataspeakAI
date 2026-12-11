"""Unified Web & Twilio AI Voice Support Router + Escalation Inbox (FE-4)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List, Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import SessionLocal, get_db
from dependencies import assert_tenant_active, get_current_user
from services import knowledge_gap_service, pii_service, tenant_llm_config_service, usage_ledger_service
from services.llm_scope import set_llm_scope
from services.voice.orchestrator import VoiceSessionOrchestrator
from services.voice.providers import VoiceProviderRouter
from services.widget_session_service import (
    extract_request_origin,
    get_widget_hmac_secret,
    is_session_origin_allowed,
    verify_widget_session_token,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/voice", tags=["Voice Support"])
_voice_router = VoiceProviderRouter()

_active_calls_lock = threading.Lock()
_active_calls_by_key: Dict[int, int] = {}
_MAX_CONCURRENT_CALLS_PER_KEY = int(os.getenv("VOICE_MAX_CONCURRENT_CALLS_PER_KEY", "5"))


def _is_voice_enabled() -> bool:
    return os.getenv("VOICE_AGENT_ENABLED", "true").strip().lower() not in ("0", "false", "no")


def _is_twilio_enabled() -> bool:
    return os.getenv("TWILIO_VOICE_ENABLED", "true").strip().lower() not in ("0", "false", "no")


def _verify_twilio_signature(request: Request, form_params: Dict[str, str]) -> None:
    auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    if not auth_token:
        raise HTTPException(status_code=403, detail="Twilio auth token is not configured.")
    sig = request.headers.get("X-Twilio-Signature", "").strip()
    if not sig:
        raise HTTPException(status_code=403, detail="Missing X-Twilio-Signature.")
    url = str(request.url)
    s = url + "".join(f"{k}{form_params[k]}" for k in sorted(form_params.keys()))
    expected = base64.b64encode(hmac.new(auth_token.encode("utf-8"), s.encode("utf-8"), hashlib.sha1).digest()).decode("ascii")
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=403, detail="Invalid X-Twilio-Signature.")


def _create_twilio_stream_token(*, tenant_id: int, widget_key_id: int, caller: str, call_sid: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "purpose": "twilio_stream",
        "tenant_id": tenant_id,
        "widget_key_id": widget_key_id,
        "caller": caller,
        "call_sid": call_sid,
        "iat": now,
        "exp": now + timedelta(minutes=10),
    }
    return jwt.encode(payload, get_widget_hmac_secret(), algorithm="HS256")


def _verify_twilio_stream_token(token: str) -> Dict[str, Any]:
    if not token:
        raise ValueError("Missing stream token")
    claims = jwt.decode(token, get_widget_hmac_secret(), algorithms=["HS256"])
    if claims.get("purpose") != "twilio_stream":
        raise ValueError("Invalid stream token purpose")
    return claims


def _extract_bearer_token(request: Request) -> str:
    hdr = request.headers.get("Authorization", "")
    if hdr.lower().startswith("bearer "):
        return hdr[7:].strip()
    raise HTTPException(status_code=401, detail="Missing Bearer widget session token")


def _widget_session_id_from_claims(claims: Dict[str, Any]) -> str:
    if claims.get("conversation_id") is not None:
        return str(claims["conversation_id"])
    return str(claims.get("visitor_id") or claims.get("jti") or "")


def _validate_widget_request(
    db: Session,
    *,
    token: str,
    origin: Optional[str],
) -> tuple[Dict[str, Any], int, models.WidgetKey]:
    claims = verify_widget_session_token(token, expected_origin=origin if origin else None)
    tenant_id = int(claims["tenant_id"])
    assert_tenant_active(db, tenant_id)
    wk_id = claims.get("widget_key_id")
    if not wk_id:
        raise HTTPException(status_code=403, detail="Missing widget key")
    wk = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == int(wk_id),
        models.WidgetKey.tenant_id == tenant_id,
    ).first()
    if wk is None or not wk.enabled:
        raise HTTPException(status_code=403, detail="Widget key is disabled or revoked")
    if origin and not is_session_origin_allowed(origin, claims, wk.allowed_origins):
        raise HTTPException(status_code=403, detail="Origin not permitted for this widget key")
    return claims, tenant_id, wk


def _build_voice_system_prompt(tenant: models.Tenant, voice_cfg: Optional[models.VoiceConfig]) -> str:
    greeting = (voice_cfg.greeting_text if voice_cfg and voice_cfg.greeting_text else None) or "Hello! How can I help you today?"
    return (
        f"You are the AI customer support voice agent for {tenant.name}. "
        f"Greet the caller concisely ({greeting}). "
        "Keep spoken replies natural, warm, and concise (1 to 3 short sentences per turn). "
        "Before calling search_public_kb, lookup_order, or check_product_stock, briefly tell the caller you are checking "
        "(for example, 'One moment while I check that for you'). "
        "Use search_public_kb for company documentation questions and lookup_order/check_product_stock for order or stock inquiries. "
        "Never fabricate order details or reveal unpublished internal documents. "
        "If the caller asks for a human or you cannot resolve their issue, call escalate_to_human."
    )


def _voice_tools_schema(allow_connector_tools: bool) -> List[Dict[str, Any]]:
    tools: List[Dict[str, Any]] = [
        {
            "name": "search_public_kb",
            "description": "Search published support documentation for the caller's question.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
        {
            "name": "escalate_to_human",
            "description": "Transfer or escalate the conversation to a human support specialist.",
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "required": ["reason"],
            },
        },
    ]
    if allow_connector_tools:
        tools.extend(
            [
                {
                    "name": "lookup_order",
                    "description": "Look up customer order status using order_number and email or phone last 4 digits.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "order_number": {"type": "string"},
                            "verifier": {"type": "string"},
                        },
                        "required": ["order_number", "verifier"],
                    },
                },
                {
                    "name": "check_product_stock",
                    "description": "Check public product stock availability.",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            ]
        )
    return tools


# ── Widget / Public Voice Endpoints ───────────────────────────────────────────


@router.get("/widget/config", response_model=schemas.WidgetVoiceConfigResponse)
def get_widget_voice_config(request: Request, db: Session = Depends(get_db)):
    token = _extract_bearer_token(request)
    origin = extract_request_origin(request)
    _, tenant_id, wk = _validate_widget_request(db, token=token, origin=origin)
    if not _is_voice_enabled():
        return schemas.WidgetVoiceConfigResponse(voice_enabled=False, web_voice_enabled=False)

    cfg = db.query(models.VoiceConfig).filter(
        models.VoiceConfig.tenant_id == tenant_id,
        models.VoiceConfig.widget_key_id == wk.id,
    ).first()
    if cfg is None or not cfg.enabled:
        return schemas.WidgetVoiceConfigResponse(voice_enabled=False, web_voice_enabled=False)
    return schemas.WidgetVoiceConfigResponse(
        voice_enabled=bool(cfg.enabled and cfg.web_voice_enabled),
        web_voice_enabled=bool(cfg.web_voice_enabled),
        greeting_text=cfg.greeting_text,
        voice_name=cfg.voice_name,
    )


@router.websocket("/web/ws")
async def web_voice_ws(websocket: WebSocket, token: str = Query(...)):
    db = SessionLocal()
    wk_id: Optional[int] = None
    acquired = False
    orch: Optional[VoiceSessionOrchestrator] = None
    event_task: Optional[asyncio.Task] = None
    try:
        if not _is_voice_enabled():
            await websocket.close(code=1008, reason="Voice agent disabled")
            return

        origin_hdr = websocket.headers.get("origin") or websocket.headers.get("referer")
        try:
            claims = verify_widget_session_token(token, expected_origin=origin_hdr if origin_hdr else None)
            tenant_id = int(claims["tenant_id"])
            assert_tenant_active(db, tenant_id)
        except HTTPException as exc:
            await websocket.close(code=1008, reason=str(exc.detail))
            return

        wk_id = int(claims["widget_key_id"]) if claims.get("widget_key_id") else None
        if wk_id is None:
            await websocket.close(code=1008, reason="Missing widget key")
            return

        wk = db.query(models.WidgetKey).filter(
            models.WidgetKey.id == wk_id,
            models.WidgetKey.tenant_id == tenant_id,
        ).first()
        if wk is None or not wk.enabled:
            await websocket.close(code=1008, reason="Widget key disabled or revoked")
            return
        if origin_hdr and not is_session_origin_allowed(origin_hdr, claims, wk.allowed_origins):
            await websocket.close(code=1008, reason="Origin not permitted")
            return

        cfg = db.query(models.VoiceConfig).filter(
            models.VoiceConfig.tenant_id == tenant_id,
            models.VoiceConfig.widget_key_id == wk_id,
        ).first()
        if cfg is None or not cfg.enabled or not cfg.web_voice_enabled:
            await websocket.close(code=1008, reason="Web voice not enabled")
            return

        with _active_calls_lock:
            curr = _active_calls_by_key.get(wk_id, 0)
            if curr >= _MAX_CONCURRENT_CALLS_PER_KEY:
                await websocket.close(code=1008, reason="Concurrent call limit reached")
                return
            _active_calls_by_key[wk_id] = curr + 1
            acquired = True

        try:
            usage_ledger_service.check_voice_minutes_quota(db, tenant_id)
        except usage_ledger_service.QuotaExceededError:
            await websocket.close(code=1008, reason="Monthly voice minutes quota exceeded")
            return

        set_llm_scope(tenant_id, None)
        tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
        runtime_cfg = tenant_llm_config_service.get_tenant_llm_config(tenant_id)
        strict_mode = bool(runtime_cfg.strict_privacy_mode) if runtime_cfg else False

        await websocket.accept()
        await websocket.send_json({"type": "session_status", "status": "connecting"})

        t_connect = time.monotonic()
        try:
            provider = await _voice_router.open_session(
                tenant_id=tenant_id,
                strict_privacy_mode=strict_mode,
                system_prompt=_build_voice_system_prompt(tenant, cfg),
                tools=_voice_tools_schema(bool(wk.allow_connector_tools)),
                voice_name=cfg.voice_name,
                runtime_config=runtime_cfg,
            )
        except Exception as exc:
            try:
                await websocket.send_json(
                    {"type": "error", "code": "provider_unavailable", "message": f"Voice provider unavailable: {exc}"}
                )
            except Exception:
                pass
            await websocket.close(code=1011, reason=f"Voice provider unavailable: {exc}")
            return

        connect_ms = int(round((time.monotonic() - t_connect) * 1000))
        logger.info(
            "voice_latency_connect tenant_id=%s engine=%s connect_ms=%s",
            tenant_id,
            provider.engine_name,
            connect_ms,
        )

        async def _send_ws(payload: Any) -> None:
            if isinstance(payload, (bytes, bytearray)):
                await websocket.send_bytes(bytes(payload))
            else:
                await websocket.send_json(payload)

        orch = VoiceSessionOrchestrator(
            db=db,
            tenant_id=tenant_id,
            widget_key_id=wk_id,
            channel="web",
            provider=provider,
            send_outbound=_send_ws,
            widget_session_id=_widget_session_id_from_claims(claims),
            client_ip=websocket.client.host if websocket.client else "0.0.0.0",
        )
        try:
            await orch.start()
        except usage_ledger_service.QuotaExceededError:
            await websocket.close(code=1008, reason="Quota exceeded")
            return

        await websocket.send_json(
            {
                "type": "session_ready",
                "engine": provider.engine_name,
                "sample_rate": orch.web_sample_rate,
            }
        )

        event_task = asyncio.create_task(orch.run_event_loop())

        async def _trigger_greeting() -> None:
            if cfg.greeting_text and hasattr(provider, "trigger_greeting"):
                try:
                    await provider.trigger_greeting(cfg.greeting_text)
                except Exception as exc:
                    logger.debug("Voice trigger_greeting notice: %s", exc)

        if cfg.greeting_text:
            asyncio.create_task(_trigger_greeting())

        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    await orch.handle_inbound_audio(msg["bytes"])
                elif msg.get("text") is not None:
                    data = json.loads(msg["text"])
                    mtype = data.get("type")
                    if mtype == "barge_in":
                        await orch.handle_barge_in()
                    elif mtype == "stop":
                        break
        except WebSocketDisconnect:
            pass
    finally:
        # Close provider & finish orchestrator BEFORE awaiting event_task to avoid teardown deadlock
        if orch is not None:
            try:
                await orch.finish()
            except Exception as exc:
                logger.warning("Voice orchestrator finish notice: %s", exc)
        if event_task is not None and not event_task.done():
            try:
                await asyncio.wait_for(event_task, timeout=1.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                event_task.cancel()
        if acquired and wk_id is not None:
            with _active_calls_lock:
                _active_calls_by_key[wk_id] = max(0, _active_calls_by_key.get(wk_id, 1) - 1)
        db.close()


@router.get("/widget/escalations/{escalation_id}/messages", response_model=List[schemas.SupportEscalationMessageResponse])
def get_widget_escalation_messages(escalation_id: int, request: Request, db: Session = Depends(get_db)):
    token = _extract_bearer_token(request)
    origin = extract_request_origin(request)
    claims, tenant_id, _ = _validate_widget_request(db, token=token, origin=origin)
    w_sess_id = _widget_session_id_from_claims(claims)

    esc = db.query(models.SupportEscalation).filter(
        models.SupportEscalation.id == escalation_id,
        models.SupportEscalation.tenant_id == tenant_id,
        models.SupportEscalation.widget_session_id == w_sess_id,
    ).first()
    if esc is None:
        raise HTTPException(status_code=404, detail="Escalation not found")

    return (
        db.query(models.SupportEscalationMessage)
        .filter(models.SupportEscalationMessage.escalation_id == esc.id)
        .order_by(models.SupportEscalationMessage.id.asc())
        .all()
    )


@router.post("/widget/escalations/{escalation_id}/messages", response_model=schemas.SupportEscalationMessageResponse)
def post_widget_escalation_message(
    escalation_id: int,
    payload: schemas.SupportEscalationMessageCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    token = _extract_bearer_token(request)
    origin = extract_request_origin(request)
    claims, tenant_id, _ = _validate_widget_request(db, token=token, origin=origin)
    w_sess_id = _widget_session_id_from_claims(claims)

    esc = db.query(models.SupportEscalation).filter(
        models.SupportEscalation.id == escalation_id,
        models.SupportEscalation.tenant_id == tenant_id,
        models.SupportEscalation.widget_session_id == w_sess_id,
    ).first()
    if esc is None:
        raise HTTPException(status_code=404, detail="Escalation not found")

    msg = models.SupportEscalationMessage(
        escalation_id=esc.id,
        tenant_id=tenant_id,
        sender_role="visitor",
        content_masked=pii_service.mask_pii_text(payload.content),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


# ── Twilio PSTN Endpoints ─────────────────────────────────────────────────────


@router.post("/twilio/incoming")
async def twilio_incoming_webhook(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    params = {str(k): str(v) for k, v in form.items()}
    _verify_twilio_signature(request, params)

    if not _is_voice_enabled() or not _is_twilio_enabled():
        return PlainTextResponse(
            "<Response><Say>Voice support is currently unavailable. Please contact us via chat.</Say><Hangup/></Response>",
            media_type="application/xml",
        )

    to_num = params.get("To", "").strip()
    from_num = params.get("From", "").strip()
    call_sid = params.get("CallSid", "").strip()
    cfg = db.query(models.VoiceConfig).filter(
        models.VoiceConfig.twilio_phone_number == to_num,
        models.VoiceConfig.enabled.is_(True),
        models.VoiceConfig.twilio_enabled.is_(True),
    ).first()
    if cfg is None:
        return PlainTextResponse(
            "<Response><Say>This support number is not active.</Say><Hangup/></Response>",
            media_type="application/xml",
        )

    try:
        assert_tenant_active(db, cfg.tenant_id)
        usage_ledger_service.check_voice_minutes_quota(db, cfg.tenant_id)
    except (HTTPException, usage_ledger_service.QuotaExceededError):
        return PlainTextResponse(
            "<Response><Say>Voice support is temporarily unavailable.</Say><Hangup/></Response>",
            media_type="application/xml",
        )

    stream_token = _create_twilio_stream_token(
        tenant_id=cfg.tenant_id,
        widget_key_id=cfg.widget_key_id,
        caller=from_num,
        call_sid=call_sid,
    )
    base_url = str(request.base_url).rstrip("/")
    ws_url = base_url.replace("https://", "wss://").replace("http://", "ws://") + "/api/voice/twilio/ws"
    action_url = f"{base_url}/api/voice/twilio/connect-action"
    twiml = (
        f'<Response><Connect action="{escape(action_url)}">'
        f'<Stream url="{escape(ws_url)}">'
        f'<Parameter name="stream_token" value="{escape(stream_token)}"/>'
        f"</Stream></Connect></Response>"
    )
    return Response(content=twiml, media_type="application/xml")


@router.post("/twilio/connect-action")
async def twilio_connect_action(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    params = {str(k): str(v) for k, v in form.items()}
    _verify_twilio_signature(request, params)

    call_sid = params.get("CallSid", "").strip()
    to_num = params.get("To", "").strip()
    sess = db.query(models.VoiceCallSession).filter(models.VoiceCallSession.external_call_sid == call_sid).first() if call_sid else None
    cfg = db.query(models.VoiceConfig).filter(
        models.VoiceConfig.twilio_phone_number == to_num,
        models.VoiceConfig.enabled.is_(True),
    ).first() if to_num else None

    if sess and sess.status == "escalated" and cfg and cfg.forwarding_phone_number:
        twiml = f"<Response><Dial>{escape(cfg.forwarding_phone_number)}</Dial></Response>"
    elif sess and sess.status == "escalated":
        twiml = "<Response><Say>Thank you for calling. A support specialist will follow up with you shortly.</Say><Hangup/></Response>"
    else:
        twiml = "<Response><Hangup/></Response>"
    return Response(content=twiml, media_type="application/xml")


@router.websocket("/twilio/ws")
async def twilio_media_ws(websocket: WebSocket):
    await websocket.accept()
    db = SessionLocal()
    orch: Optional[VoiceSessionOrchestrator] = None
    event_task: Optional[asyncio.Task] = None
    try:
        while True:
            raw_text = await websocket.receive_text()
            msg = json.loads(raw_text)
            ev = msg.get("event")
            if ev == "start":
                if not _is_voice_enabled() or not _is_twilio_enabled():
                    await websocket.close(code=1008, reason="Twilio voice disabled")
                    return
                start_meta = msg.get("start") or {}
                custom = start_meta.get("customParameters") or {}
                stream_token = str(custom.get("stream_token") or "")
                try:
                    claims = _verify_twilio_stream_token(stream_token)
                except Exception:
                    await websocket.close(code=1008, reason="Invalid or missing stream_token")
                    return

                tenant_id = int(claims["tenant_id"])
                wk_id = int(claims["widget_key_id"])
                call_sid = str(claims.get("call_sid") or start_meta.get("callSid") or "")
                stream_sid = str(msg.get("streamSid") or "")
                caller = claims.get("caller")

                try:
                    assert_tenant_active(db, tenant_id)
                    usage_ledger_service.check_voice_minutes_quota(db, tenant_id)
                except (HTTPException, usage_ledger_service.QuotaExceededError):
                    await websocket.close(code=1008, reason="Tenant unavailable or quota exceeded")
                    return

                cfg = db.query(models.VoiceConfig).filter(
                    models.VoiceConfig.tenant_id == tenant_id,
                    models.VoiceConfig.widget_key_id == wk_id,
                    models.VoiceConfig.enabled.is_(True),
                    models.VoiceConfig.twilio_enabled.is_(True),
                ).first()
                if cfg is None:
                    await websocket.close(code=1008, reason="Twilio voice not enabled")
                    return

                tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
                wk = db.query(models.WidgetKey).filter(models.WidgetKey.id == wk_id).first()
                if tenant is None or wk is None or not wk.enabled:
                    await websocket.close(code=1008)
                    return

                set_llm_scope(tenant_id, None)
                runtime_cfg = tenant_llm_config_service.get_tenant_llm_config(tenant_id)
                strict_mode = bool(runtime_cfg.strict_privacy_mode) if runtime_cfg else False
                try:
                    provider = await _voice_router.open_session(
                        tenant_id=tenant_id,
                        strict_privacy_mode=strict_mode,
                        system_prompt=_build_voice_system_prompt(tenant, cfg),
                        tools=_voice_tools_schema(bool(wk.allow_connector_tools)),
                        voice_name=cfg.voice_name,
                        runtime_config=runtime_cfg,
                    )
                except Exception:
                    await websocket.close(code=1008, reason="Voice provider unavailable")
                    return

                orch = VoiceSessionOrchestrator(
                    db=db,
                    tenant_id=tenant_id,
                    widget_key_id=wk_id,
                    channel="twilio",
                    provider=provider,
                    send_outbound=lambda payload: websocket.send_json(payload),
                    stream_sid=stream_sid,
                    external_call_sid=call_sid or None,
                    caller_phone=caller,
                )
                try:
                    await orch.start()
                except usage_ledger_service.QuotaExceededError:
                    await websocket.close(code=1008, reason="Quota exceeded")
                    return
                event_task = asyncio.create_task(orch.run_event_loop())
            elif ev == "media" and orch is not None:
                payload_b64 = (msg.get("media") or {}).get("payload") or ""
                if payload_b64:
                    await orch.handle_inbound_audio(base64.b64decode(payload_b64))
            elif ev == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if orch is not None:
            await orch.finish()
        if event_task is not None and not event_task.done():
            try:
                await asyncio.wait_for(event_task, timeout=1.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                event_task.cancel()
        db.close()


# ── Dashboard Operator Endpoints ──────────────────────────────────────────────


def _tenant_id(user: models.User) -> int:
    if user.tenant_id is None:
        raise HTTPException(status_code=403, detail="Tenant membership required")
    return int(user.tenant_id)


@router.get("/config", response_model=List[schemas.VoiceConfigResponse])
def list_voice_configs(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    tid = _tenant_id(current_user)
    return db.query(models.VoiceConfig).filter(models.VoiceConfig.tenant_id == tid).all()


@router.put("/config", response_model=schemas.VoiceConfigResponse)
def upsert_voice_config(
    payload: schemas.VoiceConfigUpsert,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    if not auth.can_manage_keys(current_user):
        raise HTTPException(status_code=403, detail="Key management permission required")
    wk = db.query(models.WidgetKey).filter(models.WidgetKey.id == payload.widget_key_id, models.WidgetKey.tenant_id == tid).first()
    if wk is None:
        raise HTTPException(status_code=404, detail="Widget key not found")

    cfg = db.query(models.VoiceConfig).filter(models.VoiceConfig.widget_key_id == wk.id).first()
    if cfg is None:
        cfg = models.VoiceConfig(tenant_id=tid, widget_key_id=wk.id)
        db.add(cfg)
    cfg.enabled = payload.enabled
    cfg.web_voice_enabled = payload.web_voice_enabled
    cfg.twilio_enabled = payload.twilio_enabled
    cfg.twilio_phone_number = payload.twilio_phone_number
    cfg.forwarding_phone_number = payload.forwarding_phone_number
    cfg.greeting_text = payload.greeting_text
    cfg.voice_name = payload.voice_name
    db.commit()
    db.refresh(cfg)
    return cfg


@router.get("/sessions", response_model=List[schemas.VoiceCallSessionResponse])
def list_voice_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    return (
        db.query(models.VoiceCallSession)
        .filter(models.VoiceCallSession.tenant_id == tid)
        .order_by(models.VoiceCallSession.id.desc())
        .limit(limit)
        .all()
    )


@router.get("/sessions/{session_id}", response_model=schemas.VoiceCallSessionResponse)
def get_voice_session_detail(
    session_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    sess = db.query(models.VoiceCallSession).filter(
        models.VoiceCallSession.id == session_id,
        models.VoiceCallSession.tenant_id == tid,
    ).first()
    if sess is None:
        raise HTTPException(status_code=404, detail="Voice session not found")
    return sess


@router.get("/escalations", response_model=List[schemas.SupportEscalationResponse])
def list_escalations(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    q = db.query(models.SupportEscalation).filter(models.SupportEscalation.tenant_id == tid)
    if status_filter:
        q = q.filter(models.SupportEscalation.status == status_filter)
    return q.order_by(models.SupportEscalation.id.desc()).all()


@router.post("/escalations/{escalation_id}/reply", response_model=schemas.SupportEscalationMessageResponse)
def reply_escalation(
    escalation_id: int,
    payload: schemas.SupportEscalationMessageCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    esc = db.query(models.SupportEscalation).filter(
        models.SupportEscalation.id == escalation_id,
        models.SupportEscalation.tenant_id == tid,
    ).first()
    if esc is None:
        raise HTTPException(status_code=404, detail="Escalation not found")
    if esc.status == "open":
        esc.status = "in_progress"
        esc.assigned_user_id = current_user.id
    msg = models.SupportEscalationMessage(
        escalation_id=esc.id,
        tenant_id=tid,
        sender_role="agent",
        sender_user_id=current_user.id,
        content_masked=pii_service.mask_pii_text(payload.content),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


@router.post("/escalations/{escalation_id}/resolve", response_model=schemas.SupportEscalationResponse)
def resolve_escalation(
    escalation_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    esc = db.query(models.SupportEscalation).filter(
        models.SupportEscalation.id == escalation_id,
        models.SupportEscalation.tenant_id == tid,
    ).first()
    if esc is None:
        raise HTTPException(status_code=404, detail="Escalation not found")
    esc.status = "resolved"
    esc.resolved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(esc)
    return esc


@router.post("/turns/{turn_id}/send-to-gaps", response_model=schemas.KnowledgeGapResponse)
def send_turn_to_knowledge_gaps(
    turn_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    turn = (
        db.query(models.VoiceCallTurn)
        .join(models.VoiceCallSession, models.VoiceCallTurn.session_id == models.VoiceCallSession.id)
        .filter(models.VoiceCallTurn.id == turn_id, models.VoiceCallSession.tenant_id == tid)
        .first()
    )
    if turn is None:
        raise HTTPException(status_code=404, detail="Voice turn not found")
    gap = knowledge_gap_service.capture_knowledge_gap(
        db,
        tid,
        turn.transcript_masked,
        "voice",
        turn.grounding_status or "unverified",
    )
    if gap is None:
        raise HTTPException(status_code=400, detail="Unable to create knowledge gap from turn")
    db.commit()
    db.refresh(gap)
    return gap


@router.post("/turns/{turn_id}/promote-eval")
def promote_turn_to_eval(
    turn_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = _tenant_id(current_user)
    turn = (
        db.query(models.VoiceCallTurn)
        .join(models.VoiceCallSession, models.VoiceCallTurn.session_id == models.VoiceCallSession.id)
        .filter(models.VoiceCallTurn.id == turn_id, models.VoiceCallSession.tenant_id == tid)
        .first()
    )
    if turn is None:
        raise HTTPException(status_code=404, detail="Voice turn not found")

    ds = db.query(models.EvaluationDataset).filter(
        models.EvaluationDataset.tenant_id == tid,
        models.EvaluationDataset.name == "Voice Support Evals",
    ).first()
    if ds is None:
        ds = models.EvaluationDataset(
            tenant_id=tid,
            name="Voice Support Evals",
            description="Promoted voice support turns for regression evaluation",
            created_by_user_id=current_user.id,
        )
        db.add(ds)
        db.flush()

    case = models.EvaluationCase(
        dataset_id=ds.id,
        tenant_id=tid,
        is_redacted=True,
        redacted_query=turn.transcript_masked,
        expected_answer=turn.transcript_masked,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return {"ok": True, "dataset_id": ds.id, "case_id": case.id}
