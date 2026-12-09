"""Dual $0 VoiceProvider abstraction, Gemini Live & Cascaded Zero-Cost engines (FE-4)."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Literal, Optional

from services.voice.audio_codec import is_speech_rms

logger = logging.getLogger(__name__)

VoiceEventType = Literal[
    "audio_chunk",
    "transcript_delta",
    "transcript_final",
    "tool_call",
    "speech_started",
    "turn_complete",
    "error",
]


class VoiceRateLimitError(RuntimeError):
    """Raised when a primary voice engine hits 429/quota or connection timeout."""


@dataclass
class VoiceEvent:
    """Normalized event emitted by any VoiceProvider implementation."""

    type: VoiceEventType
    audio: bytes = b""
    sample_rate: int = 16000
    role: str = "assistant"
    text: str = ""
    call_id: str = ""
    tool_name: str = ""
    tool_args: Dict[str, Any] = field(default_factory=dict)
    citations: List[Dict[str, Any]] = field(default_factory=list)
    grounding_status: Optional[str] = None
    error_code: str = ""
    error_message: str = ""
    retryable: bool = False


class VoiceProvider(ABC):
    """Abstract full-duplex voice engine contract."""

    engine_name: str = "base"

    @abstractmethod
    async def connect(
        self,
        *,
        system_prompt: str,
        tools: List[Dict[str, Any]],
        voice_name: str = "en-US-AriaNeural",
    ) -> None:
        """Open provider session with system prompt, tool declarations, and voice."""

    @abstractmethod
    async def send_audio(self, pcm16_16k: bytes) -> None:
        """Send 16 kHz 16-bit mono PCM audio frame to the provider."""

    @abstractmethod
    async def send_tool_result(self, call_id: str, result: Dict[str, Any]) -> None:
        """Return executed tool result back to the active provider turn."""

    @abstractmethod
    async def cancel_output(self) -> None:
        """Immediately cancel any in-flight assistant speech synthesis/stream."""

    @abstractmethod
    def events(self) -> AsyncIterator[VoiceEvent]:
        """Yield normalized VoiceEvent items from the provider."""

    @abstractmethod
    async def close(self) -> None:
        """Close underlying sockets/sessions cleanly."""


def _default_gemini_keys() -> List[str]:
    keys: List[str] = []
    multi = os.getenv("GEMINI_API_KEYS", "")
    single = os.getenv("GEMINI_API_KEY", "")
    for raw in multi.split(",") + [single]:
        k = raw.strip()
        if k and k not in keys:
            keys.append(k)
    return keys


def _default_groq_keys() -> List[str]:
    keys: List[str] = []
    multi = os.getenv("GROQ_API_KEYS", "")
    single = os.getenv("GROQ_API_KEY", "")
    for raw in multi.split(",") + [single]:
        k = raw.strip()
        if k and k not in keys:
            keys.append(k)
    return keys


class GeminiLiveVoiceProvider(VoiceProvider):
    """Gemini Live Native Audio (bidiGenerateContent WebSocket) with key rotation."""

    engine_name = "gemini_live"
    _MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"

    def __init__(
        self,
        *,
        api_keys: Optional[List[str]] = None,
        ws_connector: Optional[Callable[[str], Any]] = None,
        model: Optional[str] = None,
    ) -> None:
        self.api_keys = [k for k in (api_keys if api_keys is not None else _default_gemini_keys()) if k]
        self._ws_connector = ws_connector
        self._model = model or os.getenv("GEMINI_LIVE_MODEL", self._MODEL)
        self._ws: Any = None
        self._closed = False
        self._cancelled = False

    async def connect(
        self,
        *,
        system_prompt: str,
        tools: List[Dict[str, Any]],
        voice_name: str = "Aoede",
    ) -> None:
        if not self.api_keys:
            raise VoiceRateLimitError("No Gemini API keys configured for Gemini Live.")

        last_exc: Optional[Exception] = None
        for key in self.api_keys:
            url = (
                "wss://generativelanguage.googleapis.com/ws/"
                "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
                f"?key={key}"
            )
            try:
                if self._ws_connector is not None:
                    ws = self._ws_connector(url)
                    if asyncio.iscoroutine(ws):
                        ws = await ws
                else:
                    import websockets  # lazy import

                    ws = await asyncio.wait_for(websockets.connect(url), timeout=8.0)

                setup_payload: Dict[str, Any] = {
                    "setup": {
                        "model": self._model,
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {
                                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name or "Aoede"}}
                            },
                        },
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                    }
                }
                if tools:
                    setup_payload["setup"]["tools"] = [{"functionDeclarations": tools}]
                await ws.send(json.dumps(setup_payload))
                self._ws = ws
                self._closed = False
                return
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                if "429" in msg or "quota" in msg or "timeout" in msg:
                    continue
                continue

        raise VoiceRateLimitError(f"Gemini Live connection failed: {last_exc}")

    async def send_audio(self, pcm16_16k: bytes) -> None:
        if self._ws is None or self._closed or not pcm16_16k:
            return
        payload = {
            "realtimeInput": {
                "mediaChunks": [
                    {
                        "mimeType": "audio/pcm;rate=16000",
                        "data": base64.b64encode(pcm16_16k).decode("ascii"),
                    }
                ]
            }
        }
        await self._ws.send(json.dumps(payload))

    async def send_tool_result(self, call_id: str, result: Dict[str, Any]) -> None:
        if self._ws is None or self._closed:
            return
        payload = {
            "toolResponse": {
                "functionResponses": [
                    {
                        "id": call_id,
                        "response": result,
                    }
                ]
            }
        }
        await self._ws.send(json.dumps(payload))

    async def cancel_output(self) -> None:
        self._cancelled = True

    async def events(self) -> AsyncIterator[VoiceEvent]:
        if self._ws is None:
            return
        while not self._closed:
            try:
                raw = await self._ws.recv()
            except StopAsyncIteration:
                break
            except Exception as exc:
                msg = str(exc)
                if "429" in msg or "quota" in msg.lower():
                    yield VoiceEvent(
                        type="error",
                        error_code="rate_limit",
                        error_message=msg,
                        retryable=True,
                    )
                break

            if raw is None:
                break
            data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw

            server_content = data.get("serverContent")
            if isinstance(server_content, dict):
                if server_content.get("interrupted"):
                    self._cancelled = True
                    yield VoiceEvent(type="speech_started", role="user")
                model_turn = server_content.get("modelTurn") or {}
                for part in model_turn.get("parts") or []:
                    if not isinstance(part, dict):
                        continue
                    inline = part.get("inlineData")
                    if isinstance(inline, dict) and inline.get("data"):
                        self._cancelled = False
                        audio_bytes = base64.b64decode(inline["data"])
                        yield VoiceEvent(type="audio_chunk", audio=audio_bytes, sample_rate=24000)
                    if part.get("text"):
                        yield VoiceEvent(type="transcript_delta", role="assistant", text=str(part["text"]))
                if server_content.get("turnComplete"):
                    yield VoiceEvent(type="turn_complete")

            tool_call = data.get("toolCall")
            if isinstance(tool_call, dict):
                for fc in tool_call.get("functionCalls") or []:
                    yield VoiceEvent(
                        type="tool_call",
                        call_id=str(fc.get("id") or ""),
                        tool_name=str(fc.get("name") or ""),
                        tool_args=dict(fc.get("args") or {}),
                    )

    async def close(self) -> None:
        self._closed = True
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None


async def _default_groq_stt(pcm16_16k: bytes, api_keys: List[str]) -> str:
    if not pcm16_16k or not api_keys:
        return ""
    import httpx

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm16_16k)
    wav_bytes = buf.getvalue()

    for key in api_keys:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {key}"},
                    files={"file": ("audio.wav", wav_bytes, "audio/wav")},
                    data={"model": "whisper-large-v3-turbo"},
                )
                if resp.status_code == 200:
                    return str(resp.json().get("text") or "").strip()
        except Exception as exc:
            logger.debug("Groq STT attempt failed: %s", exc)
    return ""


async def _default_edge_tts_stream(text: str, voice_name: str) -> AsyncIterator[bytes]:
    if not text.strip():
        return
    import edge_tts  # lazy import so offline tests never require edge_tts

    communicate = edge_tts.Communicate(text, voice_name or "en-US-AriaNeural")
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            yield chunk["data"]


class CascadedZeroCostVoiceProvider(VoiceProvider):
    """$0 Cascaded Voice Engine: Groq/Cloudflare Whisper STT -> LLMGateway -> edge-tts."""

    engine_name = "cascaded_zero_cost"

    def __init__(
        self,
        *,
        stt_fn: Optional[Callable[[bytes], Awaitable[str]]] = None,
        llm_fn: Optional[Callable[..., Awaitable[str]]] = None,
        tts_fn: Optional[Callable[[str, str], AsyncIterator[bytes]]] = None,
        groq_keys: Optional[List[str]] = None,
        strict_privacy: bool = False,
        tenant_id: Optional[int] = None,
    ) -> None:
        self.strict_privacy = strict_privacy
        self.tenant_id = tenant_id
        self._groq_keys = [k for k in (groq_keys if groq_keys is not None else _default_groq_keys()) if k]
        self._stt_fn = stt_fn
        self._llm_fn = llm_fn
        self._tts_fn = tts_fn
        self._system_prompt = ""
        self._voice_name = "en-US-AriaNeural"
        self._buffer = bytearray()
        self._speech_active = False
        self._silence_frames = 0
        self._queue: asyncio.Queue[Optional[VoiceEvent]] = asyncio.Queue()
        self._closed = False
        self._cancelled = False
        self._pending_tool_results: Dict[str, asyncio.Future[Dict[str, Any]]] = {}

    async def connect(
        self,
        *,
        system_prompt: str,
        tools: List[Dict[str, Any]],
        voice_name: str = "en-US-AriaNeural",
    ) -> None:
        self._system_prompt = system_prompt
        self._voice_name = voice_name or "en-US-AriaNeural"
        self._closed = False

    async def send_audio(self, pcm16_16k: bytes) -> None:
        if self._closed or not pcm16_16k:
            return
        if is_speech_rms(pcm16_16k):
            if not self._speech_active:
                self._speech_active = True
                await self._queue.put(VoiceEvent(type="speech_started", role="user"))
            self._silence_frames = 0
            self._buffer.extend(pcm16_16k)
        elif self._speech_active:
            self._buffer.extend(pcm16_16k)
            self._silence_frames += 1
            if self._silence_frames >= 12:
                await self.flush_utterance()

    async def flush_utterance(self) -> None:
        if not self._buffer or self._closed:
            return
        audio_bytes = bytes(self._buffer)
        self._buffer.clear()
        self._speech_active = False
        self._silence_frames = 0
        self._cancelled = False

        if self._stt_fn is not None:
            transcript = await self._stt_fn(audio_bytes)
        else:
            transcript = await _default_groq_stt(audio_bytes, self._groq_keys)

        transcript = (transcript or "").strip()
        if not transcript:
            await self._queue.put(VoiceEvent(type="turn_complete"))
            return

        await self._queue.put(VoiceEvent(type="transcript_final", role="user", text=transcript))

        if self._llm_fn is not None:
            reply = await self._llm_fn(
                transcript,
                strict_privacy=self.strict_privacy,
                tenant_id=self.tenant_id,
            )
        else:
            from services.llm_generation_service import LLMGateway

            reply = await asyncio.to_thread(
                LLMGateway().generate_answer,
                prompt=f"{self._system_prompt}\n\nCustomer: {transcript}",
                tenant_id=self.tenant_id,
                strict_privacy=self.strict_privacy,
                feature="voice_call",
            )

        reply_text = (reply or "").strip()
        if reply_text and not self._cancelled:
            await self._queue.put(VoiceEvent(type="transcript_final", role="assistant", text=reply_text))
            tts_stream = (
                self._tts_fn(reply_text, self._voice_name)
                if self._tts_fn is not None
                else _default_edge_tts_stream(reply_text, self._voice_name)
            )
            async for chunk in tts_stream:
                if self._cancelled or self._closed:
                    break
                if chunk:
                    await self._queue.put(VoiceEvent(type="audio_chunk", audio=chunk, sample_rate=16000))

        await self._queue.put(VoiceEvent(type="turn_complete"))

    async def send_tool_result(self, call_id: str, result: Dict[str, Any]) -> None:
        fut = self._pending_tool_results.pop(call_id, None)
        if fut is not None and not fut.done():
            fut.set_result(result)

    async def cancel_output(self) -> None:
        self._cancelled = True

    async def events(self) -> AsyncIterator[VoiceEvent]:
        while True:
            evt = await self._queue.get()
            if evt is None:
                break
            yield evt

    async def close(self) -> None:
        self._closed = True
        self._cancelled = True
        await self._queue.put(None)


class VoiceProviderRouter:
    """Selects primary or cascaded $0 voice engine with BYOK & strict_privacy enforcement."""

    def __init__(
        self,
        *,
        gemini_factory: Optional[Callable[[List[str]], GeminiLiveVoiceProvider]] = None,
        cascaded_factory: Optional[Callable[..., CascadedZeroCostVoiceProvider]] = None,
    ) -> None:
        self._gemini_factory = gemini_factory or (lambda keys: GeminiLiveVoiceProvider(api_keys=keys))
        self._cascaded_factory = cascaded_factory or (lambda **kw: CascadedZeroCostVoiceProvider(**kw))

    def _resolve_keys(self, runtime_config: Any) -> tuple[List[str], List[str], bool]:
        """Return (gemini_keys, groq_keys, strict_privacy) honoring BYOK fail-closed policy."""
        if runtime_config is None:
            return _default_gemini_keys(), _default_groq_keys(), False

        strict = bool(getattr(runtime_config, "strict_privacy_mode", False))
        key_mode = getattr(runtime_config, "key_mode", "system")
        allow_fallback = bool(getattr(runtime_config, "byok_fallback_to_system", False))
        providers = list(getattr(runtime_config, "providers", ()) or ())

        byok_gemini = [p.api_key for p in providers if p.provider in ("gemini", "google") and p.is_enabled and p.api_key]
        byok_groq = [p.api_key for p in providers if p.provider == "groq" and p.is_enabled and p.api_key]

        if key_mode == "own" and not allow_fallback and not byok_gemini and not byok_groq:
            raise RuntimeError("Tenant BYOK policy requires an organization key (byok_fallback_to_system=False).")

        gemini_keys = byok_gemini if (key_mode == "own" and not allow_fallback) else (byok_gemini or _default_gemini_keys())
        groq_keys = byok_groq if (key_mode == "own" and not allow_fallback) else (byok_groq or _default_groq_keys())
        return gemini_keys, groq_keys, strict

    async def open_session(
        self,
        *,
        tenant_id: int,
        strict_privacy_mode: bool,
        system_prompt: str,
        tools: List[Dict[str, Any]],
        voice_name: str = "en-US-AriaNeural",
        runtime_config: Any = None,
    ) -> VoiceProvider:
        gemini_keys, groq_keys, cfg_strict = self._resolve_keys(runtime_config)
        effective_strict = bool(strict_privacy_mode or cfg_strict)
        primary_engine = os.getenv("VOICE_PRIMARY_ENGINE", "gemini_live").strip().lower()

        # strict_privacy_mode=True ALWAYS skips free-tier Gemini Live
        if effective_strict or primary_engine == "cascaded":
            provider = self._cascaded_factory(
                groq_keys=groq_keys,
                strict_privacy=effective_strict,
                tenant_id=tenant_id,
            )
            await provider.connect(system_prompt=system_prompt, tools=tools, voice_name=voice_name)
            return provider

        # Try Gemini Live first; fail over automatically on 429/timeout
        try:
            gemini = self._gemini_factory(gemini_keys)
            await gemini.connect(system_prompt=system_prompt, tools=tools, voice_name=voice_name)
            return gemini
        except (VoiceRateLimitError, asyncio.TimeoutError, Exception) as exc:
            logger.warning("GeminiLive failed (%s); failing over to CascadedZeroCostVoiceProvider", exc)
            cascaded = self._cascaded_factory(
                groq_keys=groq_keys,
                strict_privacy=effective_strict,
                tenant_id=tenant_id,
            )
            await cascaded.connect(system_prompt=system_prompt, tools=tools, voice_name=voice_name)
            return cascaded
