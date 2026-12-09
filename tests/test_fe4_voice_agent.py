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
