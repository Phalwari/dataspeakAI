"""Unified full-duplex VoiceSessionOrchestrator for Web & Twilio channels (FE-4)."""
from __future__ import annotations

import asyncio
import base64
import logging
import math
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

from sqlalchemy.orm import Session

import models
from services import guardrail_service, knowledge_gap_service, pii_service, usage_ledger_service
from services.voice.audio_codec import (
    is_speech_rms,
    pcm16_to_ulaw,
    resample_pcm16,
    ulaw_to_pcm16,
)
from services.voice.providers import VoiceEvent, VoiceProvider

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _autocapture_enabled() -> bool:
    return os.getenv("KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED", "true").strip().lower() not in ("0", "false", "no")


class VoiceSessionOrchestrator:
    """Channel-agnostic orchestrator for Web (16k PCM) and Twilio (8k u-law) voice calls."""

    def __init__(
        self,
        *,
        db: Session,
        tenant_id: int,
        widget_key_id: Optional[int],
        channel: str,
        provider: VoiceProvider,
        send_outbound: Callable[[Any], Awaitable[None]],
        stream_sid: Optional[str] = None,
        external_call_sid: Optional[str] = None,
        caller_phone: Optional[str] = None,
        widget_session_id: Optional[str] = None,
        client_ip: str = "0.0.0.0",
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.widget_key_id = widget_key_id
        self.channel = channel
        self.provider = provider
        self.send_outbound = send_outbound
        self.stream_sid = stream_sid
        self.external_call_sid = external_call_sid
        self.caller_phone = caller_phone
        self.widget_session_id = widget_session_id or f"voice-{uuid.uuid4().hex[:12]}"
        self.client_ip = client_ip

        self.session: Optional[models.VoiceCallSession] = None
        self.request_id = f"voice-{uuid.uuid4().hex}"
        self._reservation_active: bool = False
        self._started_mono = time.monotonic()
        self._audio_queue: asyncio.Queue[Optional[bytes]] = asyncio.Queue()
        self._outbound_task: Optional[asyncio.Task] = None
        self._last_user_question: str = ""
        self._first_user_question: str = ""
        self._user_turn_count: int = 0
        self._assistant_turn_count: int = 0
        self._last_citations: List[Dict[str, Any]] = []
        self._last_grounding_status: Optional[str] = None
        self._pending_tool_calls: List[Dict[str, Any]] = []
        self._escalated: bool = False
        self._finished: bool = False
        self._output_active: bool = False
        self._first_audio_logged: bool = False
        self.web_sample_rate: int = int(getattr(provider, "preferred_sample_rate", 16000)) if channel == "web" else 16000

    async def start(self) -> models.VoiceCallSession:
        usage_ledger_service.check_voice_minutes_quota(self.db, self.tenant_id)
        usage_ledger_service.reserve_monthly_quota(
            self.db,
            self.tenant_id,
            self.request_id,
            units=1,
            feature="voice_call",
            ttl_seconds=1800,
        )
        self._reservation_active = True
        masked_caller = (
            pii_service.mask_pii_text(self.caller_phone)
            if self.caller_phone
            else (f"web-{self.widget_session_id[-8:]}" if self.channel == "web" else None)
        )
        sess = models.VoiceCallSession(
            tenant_id=self.tenant_id,
            widget_key_id=self.widget_key_id,
            channel=self.channel,
            provider_engine=self.provider.engine_name,
            external_call_sid=self.external_call_sid,
            caller_identifier_masked=masked_caller,
            status="active",
            duration_seconds=0,
            started_at=_utc_now(),
        )
        self.db.add(sess)
        self.db.commit()
        self.db.refresh(sess)
        self.session = sess
        self._started_mono = time.monotonic()
        self._outbound_task = asyncio.create_task(self._outbound_worker())
        return sess

    async def _outbound_worker(self) -> None:
        while True:
            try:
                chunk = await self._audio_queue.get()
                if chunk is None:
                    break
                self._output_active = True
                if self.channel == "twilio":
                    pcm_8k = resample_pcm16(chunk, 16000, 8000)
                    ulaw = pcm16_to_ulaw(pcm_8k)
                    await self.send_outbound(
                        {
                            "event": "media",
                            "streamSid": self.stream_sid or "",
                            "media": {"payload": base64.b64encode(ulaw).decode("ascii")},
                        }
                    )
                else:
                    await self.send_outbound(chunk)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Voice outbound worker notice: %s", exc)
            finally:
                self._output_active = False

    async def handle_inbound_audio(self, raw_audio: bytes) -> None:
        if not raw_audio or self._finished:
            return
        if self.channel == "twilio":
            pcm_8k = ulaw_to_pcm16(raw_audio)
            pcm_in = resample_pcm16(pcm_8k, 8000, 16000)
            in_rate = 16000
        else:
            pcm_in = raw_audio
            in_rate = self.web_sample_rate

        if self._output_active and is_speech_rms(pcm_in):
            await self.handle_barge_in()

        try:
            await self.provider.send_audio(pcm_in, sample_rate=in_rate)
        except TypeError:
            await self.provider.send_audio(pcm_in)

    async def handle_barge_in(self) -> None:
        """Idempotent instant barge-in: drain outbound queue, cancel active output, clear channel."""
        drained = False
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
                drained = True
            except asyncio.QueueEmpty:
                break

        was_active = self._output_active or drained
        self._output_active = False

        if self._outbound_task is not None and not self._outbound_task.done() and was_active:
            self._outbound_task.cancel()
            try:
                await asyncio.wait_for(self._outbound_task, timeout=0.15)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            self._outbound_task = asyncio.create_task(self._outbound_worker())

        if was_active:
            await self.provider.cancel_output()
            if self.channel == "twilio":
                await self.send_outbound({"event": "clear", "streamSid": self.stream_sid or ""})
            else:
                await self.send_outbound({"type": "clear_audio"})

    async def run_event_loop(self) -> None:
        async for evt in self.provider.events():
            if self._finished:
                break
            if evt.type == "speech_started":
                await self.handle_barge_in()
            elif evt.type == "audio_chunk" and evt.audio:
                target_rate = self.web_sample_rate if self.channel == "web" else 16000
                pcm_out = (
                    resample_pcm16(evt.audio, evt.sample_rate, target_rate)
                    if evt.sample_rate != target_rate
                    else evt.audio
                )
                if not self._first_audio_logged:
                    self._first_audio_logged = True
                    first_ms = int(round((time.monotonic() - self._started_mono) * 1000))
                    logger.info(
                        "voice_latency_first_audio tenant_id=%s engine=%s first_audio_ms=%s sample_rate=%s",
                        self.tenant_id,
                        self.provider.engine_name,
                        first_ms,
                        target_rate,
                    )
                await self._audio_queue.put(pcm_out)
            elif evt.type == "transcript_delta":
                if self.channel == "web" and evt.text:
                    await self.send_outbound(
                        {"type": "transcript_delta", "role": evt.role, "text": pii_service.mask_pii_text(evt.text)}
                    )
            elif evt.type == "transcript_final":
                self._record_turn(evt)
                if self.channel == "web" and evt.text:
                    await self.send_outbound(
                        {
                            "type": "transcript_final",
                            "role": evt.role,
                            "text": pii_service.mask_pii_text(evt.text),
                            "grounding_status": evt.grounding_status or self._last_grounding_status,
                        }
                    )
                    if evt.role == "user":
                        await self.send_outbound({"type": "agent_state", "state": "thinking"})
            elif evt.type == "tool_call":
                if self.channel == "web":
                    await self.send_outbound({"type": "agent_state", "state": "searching", "tool": evt.tool_name})
                t0 = time.monotonic()
                result = await self._execute_tool(evt.tool_name, evt.tool_args)
                tool_ms = int(round((time.monotonic() - t0) * 1000))
                logger.info(
                    "voice_latency_tool tenant_id=%s engine=%s tool=%s tool_ms=%s",
                    self.tenant_id,
                    self.provider.engine_name,
                    evt.tool_name,
                    tool_ms,
                )
                if self.channel == "web":
                    await self.send_outbound({"type": "agent_state", "state": "thinking"})
                await self.provider.send_tool_result(evt.call_id, result)
            elif evt.type == "turn_complete":
                while not self._audio_queue.empty() and not self._finished:
                    await asyncio.sleep(0.005)
                if self.channel == "web":
                    await self.send_outbound({"type": "turn_complete"})
            elif evt.type == "error":
                logger.warning("Voice provider error (%s): %s", evt.error_code, evt.error_message)
                if self.channel == "web":
                    await self.send_outbound({"type": "error", "code": evt.error_code, "message": evt.error_message})

    def _allowed_document_ids(self) -> Optional[Set[int]]:
        if self.widget_key_id is None:
            return None
        rows = (
            self.db.query(models.WidgetKeyDocument.document_id)
            .filter(models.WidgetKeyDocument.widget_key_id == self.widget_key_id)
            .all()
        )
        return {r[0] for r in rows}

    async def _execute_tool(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        self._pending_tool_calls.append({"name": tool_name, "args_keys": sorted(args.keys())})
        if tool_name == "search_public_kb":
            from routers.chat import retrieve_rag_chunks

            query = str(args.get("query") or self._last_user_question or "").strip()
            allowed_ids = self._allowed_document_ids()
            chunks = retrieve_rag_chunks(
                query,
                self.tenant_id,
                self.db,
                top_k=5,
                allowed_document_ids=allowed_ids,
                caller_principals={"widget:public"},
            )
            citations = []
            parts = []
            for ch in chunks:
                meta = ch.get("metadata") or {}
                safe_text = guardrail_service.sanitize_evidence_text(str(ch.get("content") or ""))
                parts.append(safe_text)
                citations.append(
                    {
                        "document_id": meta.get("document_id"),
                        "filename": meta.get("filename"),
                        "score": ch.get("score"),
                    }
                )
            self._last_citations = citations
            self._last_grounding_status = "supported" if chunks else "abstained"
            return {"ok": bool(chunks), "evidence": "\n---\n".join(parts), "citations": citations}

        if tool_name in ("lookup_order", "check_product_stock"):
            if self.widget_key_id is None:
                return {"ok": False, "message": "Connector tools require a valid widget key."}
            wk = self.db.query(models.WidgetKey).filter(models.WidgetKey.id == self.widget_key_id).first()
            if wk is None or not getattr(wk, "allow_connector_tools", False):
                return {"ok": False, "message": "Connector tools are disabled for this widget key."}

            from services.connectors.lookup_guard import default_lookup_guard
            from services.connectors.shopify_connector import ShopifyConnector, is_shopify_enabled

            if not is_shopify_enabled():
                return {"ok": False, "message": "Shopify connector is currently disabled."}

            installs = (
                self.db.query(models.ConnectorInstallation)
                .filter(
                    models.ConnectorInstallation.tenant_id == self.tenant_id,
                    models.ConnectorInstallation.provider == "shopify",
                    models.ConnectorInstallation.status == "active",
                )
                .all()
            )
            if not installs:
                return {"ok": False, "message": "No active Shopify store connected."}

            connector = ShopifyConnector(tenant_id=self.tenant_id, installation_id=installs[0].id)
            tools = connector.get_agent_tools()
            if tool_name == "lookup_order":
                order_num = str(args.get("order_number") or "")
                verifier = str(args.get("verifier") or "")
                if default_lookup_guard.is_locked(
                    tenant_id=self.tenant_id,
                    widget_key_id=self.widget_key_id,
                    client_ip=self.client_ip,
                    session_id=self.widget_session_id,
                    order_number=order_num,
                ):
                    return {
                        "ok": False,
                        "message": "Too many failed order verification attempts. Please try again later.",
                    }
                res = await asyncio.to_thread(
                    tools["lookup_order"],
                    order_number=order_num,
                    verifier=verifier,
                    verified_caller_phone=self.caller_phone if self.channel == "twilio" else None,
                )
                if res.ok:
                    default_lookup_guard.reset(
                        tenant_id=self.tenant_id,
                        widget_key_id=self.widget_key_id,
                        client_ip=self.client_ip,
                        session_id=self.widget_session_id,
                        order_number=order_num,
                    )
                else:
                    default_lookup_guard.record_failure(
                        db=self.db,
                        tenant_id=self.tenant_id,
                        widget_key_id=self.widget_key_id,
                        client_ip=self.client_ip,
                        session_id=self.widget_session_id,
                        order_number=order_num,
                    )
                return {"ok": res.ok, "message": res.message, "data": res.data}
            res = await asyncio.to_thread(tools["check_product_stock"], query=str(args.get("query") or ""))
            return {"ok": res.ok, "message": res.message, "data": res.data}

        if tool_name == "escalate_to_human":
            return await self.execute_escalate_to_human(str(args.get("reason") or "Customer requested human agent"))

        return {"ok": False, "message": f"Tool '{tool_name}' is not permitted in voice sessions."}

    def _record_turn(self, evt: VoiceEvent) -> None:
        if self.session is None:
            return
        masked = pii_service.mask_pii_text(evt.text or "")
        g_status = evt.grounding_status or (self._last_grounding_status if evt.role == "assistant" else None)
        if evt.role == "user":
            self._last_user_question = evt.text or ""
            self._user_turn_count += 1
            if not self._first_user_question and (evt.text or "").strip():
                self._first_user_question = (evt.text or "").strip()
        elif evt.role == "assistant":
            self._assistant_turn_count += 1

        turn = models.VoiceCallTurn(
            session_id=self.session.id,
            role=evt.role,
            transcript_masked=masked,
            citations_json=(evt.citations or self._last_citations or None) if evt.role == "assistant" else None,
            tool_calls_json=(self._pending_tool_calls or None) if evt.role == "assistant" else None,
            grounding_status=g_status,
        )
        self.db.add(turn)
        self.db.commit()

        if evt.role == "assistant":
            self._last_citations = []
            self._pending_tool_calls = []
            self._last_grounding_status = None
            if g_status in ("abstained", "unverified") and self._last_user_question and _autocapture_enabled():
                knowledge_gap_service.capture_knowledge_gap(
                    self.db,
                    self.tenant_id,
                    self._last_user_question,
                    "voice",
                    g_status,
                )
                self.db.commit()

    async def execute_escalate_to_human(self, reason: str) -> Dict[str, Any]:
        """Pragmatic Dual Handoff: SupportEscalation + email + Web takeover / Twilio <Dial>."""
        masked_reason = pii_service.mask_pii_text(reason or "Customer requested human agent")
        summary_parts = [f"Escalated ({self.channel}): {masked_reason}"]
        if self._last_user_question:
            summary_parts.append(f"Last question: {pii_service.mask_pii_text(self._last_user_question)}")
        summary = " | ".join(summary_parts)

        esc = models.SupportEscalation(
            tenant_id=self.tenant_id,
            voice_session_id=self.session.id if self.session else None,
            widget_session_id=self.widget_session_id if self.channel == "web" else None,
            channel=self.channel,
            status="open",
            summary_text=summary,
        )
        self.db.add(esc)
        self.db.flush()

        init_msg = models.SupportEscalationMessage(
            escalation_id=esc.id,
            tenant_id=self.tenant_id,
            sender_role="system",
            content_masked=summary,
        )
        self.db.add(init_msg)

        if self.session is not None:
            self.session.status = "escalated"
            self.session.summary_text = summary

        if self._last_user_question and _autocapture_enabled():
            knowledge_gap_service.capture_knowledge_gap(
                self.db,
                self.tenant_id,
                self._last_user_question,
                "voice",
                "escalated",
            )
        self.db.commit()
        self.db.refresh(esc)
        self._escalated = True

        # Best-effort email alert to tenant admins
        try:
            from services.email_service import send_email

            admins = (
                self.db.query(models.User)
                .filter(models.User.tenant_id == self.tenant_id, models.User.role == "Admin", models.User.is_active.is_(True))
                .all()
            )
            for adm in admins:
                if adm.email:
                    send_email(
                        to=adm.email,
                        subject=f"[DataSpeakAI] Support Escalation #{esc.id} ({self.channel})",
                        text_body=summary,
                    )
        except Exception as exc:
            logger.warning("Escalation admin email failed: %s", exc)

        if self.channel == "web":
            await self.send_outbound(
                {
                    "type": "escalation_started",
                    "escalation_id": esc.id,
                    "summary": summary,
                }
            )
        return {"ok": True, "escalation_id": esc.id, "status": "escalated", "summary": summary}

    async def finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._outbound_task is not None and not self._outbound_task.done():
            await self._audio_queue.put(None)
            try:
                await asyncio.wait_for(self._outbound_task, timeout=0.5)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                self._outbound_task.cancel()

        await self.provider.close()

        duration = max(1, int(round(time.monotonic() - self._started_mono)))
        billable_minutes = max(1, int(math.ceil(duration / 60.0)))
        if self.session is not None:
            self.session.duration_seconds = duration
            if self.session.status == "active":
                self.session.status = "escalated" if self._escalated else "completed"
            if not self.session.summary_text:
                turn_summary = f"{self.channel.capitalize()} voice call ({self._user_turn_count} user, {self._assistant_turn_count} agent turns)"
                if self._first_user_question:
                    topic = pii_service.mask_pii_text(self._first_user_question)[:160]
                    self.session.summary_text = f"{turn_summary}: {topic}"
                else:
                    self.session.summary_text = turn_summary
            self.session.ended_at = _utc_now()
            self.db.commit()

        if self._reservation_active:
            try:
                usage_ledger_service.settle_usage_reservation(
                    self.db,
                    self.request_id,
                    tenant_id=self.tenant_id,
                    feature="voice_call",
                    provider=self.provider.engine_name,
                    billable_units=billable_minutes,
                    outcome="completed",
                    metadata={"channel": self.channel, "duration_seconds": duration},
                )
            except Exception as exc:
                logger.warning("Voice usage settlement failed: %s", exc)
