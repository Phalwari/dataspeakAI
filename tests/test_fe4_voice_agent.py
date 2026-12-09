"""
tests/test_fe4_voice_agent.py
------------------------------
Phase FE-4 — $0 Dual-Channel AI Voice Calling Customer Support Agent.
All tests run $0 and 100% offline.
"""
from __future__ import annotations

from pathlib import Path
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

import models


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_migration_027_upgrade_downgrade_upgrade_sqlite(tmp_path):
    db_file = tmp_path / "alembic_027.db"
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["027_voice_sessions_and_escalations"]

    command.upgrade(cfg, "head")

    engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    assert "voice_configs" in tables
    assert "voice_call_sessions" in tables
    assert "voice_call_turns" in tables
    assert "support_escalations" in tables
    assert "support_escalation_messages" in tables

    command.downgrade(cfg, "-1")
    insp_down = sa.inspect(engine)
    tables_down = set(insp_down.get_table_names())
    assert "voice_configs" not in tables_down
    assert "voice_call_sessions" not in tables_down
    assert "voice_call_turns" not in tables_down
    assert "support_escalations" not in tables_down
    assert "support_escalation_messages" not in tables_down

    command.upgrade(cfg, "head")
    insp_up = sa.inspect(engine)
    assert "voice_configs" in set(insp_up.get_table_names())
    engine.dispose()

    assert hasattr(models, "VoiceConfig")
    assert hasattr(models, "VoiceCallSession")
    assert hasattr(models, "VoiceCallTurn")
    assert hasattr(models, "SupportEscalation")
    assert hasattr(models, "SupportEscalationMessage")


def test_ulaw_pcm16_codec_roundtrip_resampling_and_vad():
    import math
    import struct
    from services.voice.audio_codec import (
        ulaw_to_pcm16,
        pcm16_to_ulaw,
        resample_pcm16,
        compute_rms_energy,
        is_speech_rms,
    )
    from services.voice.providers import VoiceEvent, VoiceProvider

    # 20ms of 440Hz sine wave at 16kHz (320 samples -> 640 bytes)
    samples = [int(12000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(320)]
    pcm16_16k = struct.pack("<" + "h" * len(samples), *samples)

    assert compute_rms_energy(pcm16_16k) > 0.1
    assert is_speech_rms(pcm16_16k) is True
    silence = b"\x00" * 640
    assert compute_rms_energy(silence) == 0.0
    assert is_speech_rms(silence) is False

    pcm16_8k = resample_pcm16(pcm16_16k, 16000, 8000)
    assert len(pcm16_8k) == 320  # 160 samples * 2 bytes

    ulaw = pcm16_to_ulaw(pcm16_8k)
    assert len(ulaw) == 160

    decoded_8k = ulaw_to_pcm16(ulaw)
    assert len(decoded_8k) == 320
    assert compute_rms_energy(decoded_8k) > 0.05

    upsampled_16k = resample_pcm16(decoded_8k, 8000, 16000)
    assert len(upsampled_16k) == 640

    evt = VoiceEvent(type="speech_started")
    assert evt.type == "speech_started"

    with pytest.raises(TypeError):
        VoiceProvider()  # type: ignore[abstract]


def test_gemini_live_provider_streams_audio_and_tool_calls():
    import asyncio
    import json
    from services.voice.providers import GeminiLiveVoiceProvider

    sent_frames = []

    class FakeWS:
        def __init__(self):
            self._incoming = [
                json.dumps({
                    "serverContent": {
                        "modelTurn": {
                            "parts": [
                                {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": "AAAA"}},
                                {"text": "Checking your order now."},
                            ]
                        },
                        "turnComplete": True,
                    }
                }),
                json.dumps({
                    "toolCall": {
                        "functionCalls": [
                            {"id": "call-1", "name": "lookup_order", "args": {"order_number": "1001"}}
                        ]
                    }
                }),
            ]

        async def send(self, payload: str):
            sent_frames.append(json.loads(payload))

        async def recv(self):
            if self._incoming:
                return self._incoming.pop(0)
            raise StopAsyncIteration

        async def close(self):
            return None

    async def _run():
        provider = GeminiLiveVoiceProvider(
            api_keys=["fake-gemini-key"],
            ws_connector=lambda url: FakeWS(),
        )
        await provider.connect(system_prompt="You are helpful.", tools=[], voice_name="Aoede")
        await provider.send_audio(b"\x01\x00" * 160)
        await provider.send_tool_result("call-1", {"ok": True})

        events = []
        async for evt in provider.events():
            events.append(evt)
        await provider.close()

        assert any(e.type == "audio_chunk" and len(e.audio) > 0 for e in events)
        assert any(e.type == "tool_call" and e.tool_name == "lookup_order" and e.call_id == "call-1" for e in events)
        assert len(sent_frames) >= 2

    asyncio.run(_run())


def test_cascaded_provider_stt_llm_tts_streaming():
    import asyncio
    import sys
    from services.voice.providers import CascadedZeroCostVoiceProvider

    assert "edge_tts" not in sys.modules

    async def fake_stt(pcm16_16k: bytes) -> str:
        return "Where is my order?"

    async def fake_llm(text: str, *, strict_privacy: bool, tenant_id: int | None):
        return f"Echo: {text} (strict={strict_privacy})"

    async def fake_tts(text: str, voice_name: str):
        yield b"\x10\x00" * 160
        yield b"\x20\x00" * 160

    async def _run():
        provider = CascadedZeroCostVoiceProvider(
            stt_fn=fake_stt,
            llm_fn=fake_llm,
            tts_fn=fake_tts,
            strict_privacy=False,
            tenant_id=1,
        )
        await provider.connect(system_prompt="Help", tools=[], voice_name="en-US-AriaNeural")
        await provider.send_audio(b"\x00\x20" * 320)
        await provider.flush_utterance()

        events = []
        async for evt in provider.events():
            events.append(evt)
            if evt.type == "turn_complete":
                break
        await provider.close()

        assert any(e.type == "transcript_final" and e.role == "user" and "Where is my order?" in e.text for e in events)
        assert any(e.type == "audio_chunk" and len(e.audio) > 0 for e in events)
        assert any(e.type == "turn_complete" for e in events)

    asyncio.run(_run())


def test_voice_router_429_failover_and_strict_privacy_and_byok(monkeypatch):
    import asyncio
    from services.voice.providers import (
        VoiceProviderRouter,
        GeminiLiveVoiceProvider,
        CascadedZeroCostVoiceProvider,
        VoiceRateLimitError,
    )
    from services.tenant_llm_config_service import TenantLLMRuntimeConfig, TenantBYOKProviderConfig

    class FailingGemini(GeminiLiveVoiceProvider):
        async def connect(self, **kwargs):
            raise VoiceRateLimitError("429 quota exceeded")

    async def _run():
        monkeypatch.setenv("VOICE_PRIMARY_ENGINE", "gemini_live")
        router = VoiceProviderRouter(
            gemini_factory=lambda keys: FailingGemini(api_keys=keys or ["k1"]),
            cascaded_factory=lambda **kw: CascadedZeroCostVoiceProvider(
                stt_fn=lambda b: None, llm_fn=lambda t, **k: t, tts_fn=None, **kw
            ),
        )
        provider = await router.open_session(
            tenant_id=1,
            strict_privacy_mode=False,
            system_prompt="hi",
            tools=[],
            runtime_config=TenantLLMRuntimeConfig(
                tenant_id=1,
                strict_privacy_mode=False,
                byok_fallback_to_system=True,
                providers=(TenantBYOKProviderConfig(id=1, provider="gemini", label="g", api_key="k1", base_url=None, model=None, priority=1, is_enabled=True),),
                key_mode="own",
            ),
        )
        assert provider.engine_name == "cascaded_zero_cost"

        gemini_called = {"count": 0}

        class SpyGemini(GeminiLiveVoiceProvider):
            async def connect(self, **kwargs):
                gemini_called["count"] += 1

        router_strict = VoiceProviderRouter(
            gemini_factory=lambda keys: SpyGemini(api_keys=keys or ["k1"]),
            cascaded_factory=lambda **kw: CascadedZeroCostVoiceProvider(
                stt_fn=lambda b: None, llm_fn=lambda t, **k: t, tts_fn=None, **kw
            ),
        )
        strict_provider = await router_strict.open_session(
            tenant_id=3,
            strict_privacy_mode=True,
            system_prompt="hi",
            tools=[],
        )
        assert strict_provider.engine_name == "cascaded_zero_cost"
        assert strict_provider.strict_privacy is True
        assert gemini_called["count"] == 0

        with pytest.raises(RuntimeError, match="BYOK"):
            await router_strict.open_session(
                tenant_id=2,
                strict_privacy_mode=False,
                system_prompt="hi",
                tools=[],
                runtime_config=TenantLLMRuntimeConfig(
                    tenant_id=2,
                    strict_privacy_mode=False,
                    byok_fallback_to_system=False,
                    providers=(),
                    key_mode="own",
                ),
            )

    asyncio.run(_run())
