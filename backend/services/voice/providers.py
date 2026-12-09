"""Dual $0 VoiceProvider abstraction, Gemini Live & Cascaded Zero-Cost engines (FE-4)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Literal, Optional


VoiceEventType = Literal[
    "audio_chunk",
    "transcript_delta",
    "transcript_final",
    "tool_call",
    "speech_started",
    "turn_complete",
    "error",
]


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
