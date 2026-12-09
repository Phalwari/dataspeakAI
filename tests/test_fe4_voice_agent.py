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
