from pathlib import Path

import pytest

from benchmarks.pillars.pillar5_concurrency import (
    launch_isolated_uvicorn,
    measure_sse_stream_timings,
    run_pillar5,
)


def test_measure_sse_stream_timings_captures_post_stream_freeze():
    timings = measure_sse_stream_timings(
        [
            (0.4, 'data: {"token": "Hello"}\n'),
            (1.0, 'data: {"token": " world"}\n'),
            (3.5, 'data: {"done": true}\n'),
        ]
    )
    assert timings["ttft_s"] == 0.4
    assert timings["last_token_s"] == 1.0
    assert timings["post_stream_freeze_s"] == 2.5
    assert timings["total_s"] == 3.5


def test_launch_isolated_uvicorn_fails_fast_with_stderr_on_early_exit(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        "benchmarks.pillars.pillar5_concurrency._UVICORN_CMD_OVERRIDE",
        ["python", "-c", "import sys; sys.stderr.write('bind failed'); sys.exit(1)"],
    )
    with pytest.raises(RuntimeError, match="bind failed"):
        launch_isolated_uvicorn(tmp_path, port=59999, mode="deterministic")


def test_measure_sse_stream_timings_handles_delta_and_done_marker():
    timings = measure_sse_stream_timings(
        [
            (0.2, 'data: {"delta": "Hi"}\n'),
            (0.8, 'data: {"chunk": "!"}\n'),
            (1.1, "data: [DONE]\n"),
        ]
    )
    assert timings["ttft_s"] == 0.2
    assert timings["last_token_s"] == 0.8
    assert timings["post_stream_freeze_s"] == 0.3
    assert timings["total_s"] == 1.1


def test_run_pillar5_deterministic_with_stub_server(tmp_path: Path, monkeypatch):
    import sys

    port = 58991
    server_script = (
        "import json, sys; from http.server import BaseHTTPRequestHandler, HTTPServer\n"
        "class H(BaseHTTPRequestHandler):\n"
        "  def do_GET(self):\n"
        "    if self.path.startswith('/health'):\n"
        "      body = b'{\"status\":\"alive\"}'\n"
        "    elif self.path.startswith('/api/auth/me'):\n"
        "      auth = self.headers.get('Authorization', '')\n"
        "      body = json.dumps({'tenant_id': 1, 'email': 'a@test'}).encode()\n"
        "    elif self.path.startswith('/api/widget/config'):\n"
        "      body = json.dumps({'bot_name': 'Eval Bot'}).encode()\n"
        "    else:\n"
        "      body = b'{}'\n"
        "    self.send_response(200)\n"
        "    self.send_header('Content-Type', 'application/json')\n"
        "    self.end_headers()\n"
        "    self.wfile.write(body)\n"
        "  def log_message(self, *a): pass\n"
        f"HTTPServer(('127.0.0.1', {port}), H).serve_forever()\n"
    )
    monkeypatch.setattr(
        "benchmarks.pillars.pillar5_concurrency._find_free_port", lambda: port
    )
    monkeypatch.setattr(
        "benchmarks.pillars.pillar5_concurrency._UVICORN_CMD_OVERRIDE",
        [sys.executable, "-c", server_script],
    )
    monkeypatch.setattr(
        "benchmarks.pillars.pillar5_concurrency._seed_isolated_eval_db",
        lambda db_path: {
            "northstar": {
                "tenant_id": 1,
                "email": "eval_a@northstar.test",
                "token": "tok-a",
                "public_key": "pk_live_a",
                "bot_name": "NorthStar Assistant",
            },
            "cloudpulse": {
                "tenant_id": 1,
                "email": "eval_b@cloudpulse.test",
                "token": "tok-b",
                "public_key": "pk_live_b",
                "bot_name": "CloudPulse Assistant",
            },
        },
    )

    result = run_pillar5(tmp_path, mode="deterministic", concurrency=2, duration_s=1)
    assert result.pillar == 5
    assert result.status == "PASS"
    assert result.metrics["total_requests"] > 0
    assert result.metrics["error_rate"] == 0.0
    assert result.metrics["cross_tenant_bleed"] == 0
    assert result.metrics["audit_trap_4"]["trap_id"] == 4
    assert result.metrics["audit_trap_4"]["status"] == "SKIPPED"
