import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base  # noqa: E402


def _make_db(tmp_path: Path):
    db_path = tmp_path / "fe5_e2e.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, Session


def test_run_expansion_evals_offline_gate_and_cwd_independence(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "true")
    monkeypatch.setenv("VOICE_AGENT_ENABLED", "true")
    monkeypatch.setenv("KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED", "true")
    monkeypatch.setenv("SUPERADMIN_WRITE_ACTIONS_ENABLED", "true")

    from scripts.run_expansion_evals import evaluate_expansion_gates, run_ci_offline

    # Verify CWD independence (run from backend/)
    monkeypatch.chdir(BACKEND_DIR)
    _, Session = _make_db(tmp_path)
    with Session() as db:
        summary = run_ci_offline(db)

    assert summary["tier"] == "ci-offline"
    assert summary["total_cases"] >= 40
    assert summary["gate_failures"] == []

    # Verify fail-closed behavior when a Section 10 gate drops below threshold
    bad_summary = dict(summary)
    bad_summary["metrics"] = dict(summary["metrics"])
    bad_summary["metrics"]["superadmin_rbac_block_rate"] = 0.5
    failures = evaluate_expansion_gates(bad_summary, tier="ci-offline")
    assert len(failures) >= 1
