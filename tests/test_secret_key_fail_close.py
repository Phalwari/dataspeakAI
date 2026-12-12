import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"


def _run_import(stmt: str, env_overrides: dict[str, str | None]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)
    # database.py / main.py call load_dotenv(); a developer's backend/.env would put SECRET_KEY back
    # and hide the fail-close behaviour under test. Keep the subprocess to the env given here.
    env["PYTHON_DOTENV_DISABLED"] = "1"
    for k, v in env_overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return subprocess.run(
        [sys.executable, "-c", stmt],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )


def test_auth_fails_closed_in_production_when_secret_missing():
    res = _run_import("import auth", {"ENVIRONMENT": "production", "SECRET_KEY": None})
    assert res.returncode != 0
    assert "RuntimeError" in res.stderr


def test_auth_fails_closed_in_production_when_secret_whitespace_or_default():
    for bad in ("   ", "dataspeakai-default-encryption-secret-key-32b"):
        res = _run_import("import auth", {"ENVIRONMENT": "production", "SECRET_KEY": bad})
        assert res.returncode != 0
        assert "RuntimeError" in res.stderr


def test_main_fails_closed_in_production_when_secret_missing_or_default():
    for bad in (None, "   ", "dataspeakai-default-encryption-secret-key-32b"):
        res = _run_import(
            "import main",
            {
                "ENVIRONMENT": "production",
                "WIDGET_HMAC_SECRET": "prod-widget-hmac-secret-64b-test",
                "SECRET_KEY": bad,
            },
        )
        assert res.returncode != 0
        assert "RuntimeError" in res.stderr


def test_auth_allows_fallback_in_development():
    res = _run_import(
        "import auth; assert bool(auth.SECRET_KEY)",
        {"ENVIRONMENT": "development", "SECRET_KEY": None},
    )
    assert res.returncode == 0
