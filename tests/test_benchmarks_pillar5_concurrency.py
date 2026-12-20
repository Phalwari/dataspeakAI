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
        "      body = json.dumps({'widget_title': 'Eval Bot'}).encode()\n"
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
                "widget_title": "NorthStar Assistant",
            },
            "cloudpulse": {
                "tenant_id": 1,
                "email": "eval_b@cloudpulse.test",
                "token": "tok-b",
                "public_key": "pk_live_b",
                "widget_title": "CloudPulse Assistant",
            },
        },
    )

    result = run_pillar5(tmp_path, mode="deterministic", concurrency=2, duration_s=1)
    assert result.pillar == 5
    assert result.status == "PASS"
    assert result.metrics["total_requests"] > 0
    assert result.metrics["error_rate"] == 0.0
    assert result.metrics["cross_tenant_bleed"] == 0
    assert "widget_config_p95_ms" in result.metrics
    assert "faq_cache_p95_ms" not in result.metrics
    assert result.metrics["audit_trap_4"]["trap_id"] == 4
    assert result.metrics["audit_trap_4"]["status"] == "SKIPPED"


def test_seed_isolated_eval_db_creates_valid_orm_rows_and_matching_tokens(tmp_path: Path):
    import jwt
    from benchmarks.pillars.pillar5_concurrency import (
        _build_uvicorn_env,
        _seed_isolated_eval_db,
    )

    db_path = tmp_path / "seed.db"
    seeded = _seed_isolated_eval_db(db_path)
    assert set(seeded.keys()) == {"northstar", "cloudpulse"}
    assert seeded["northstar"]["tenant_id"] != seeded["cloudpulse"]["tenant_id"]
    assert seeded["northstar"]["widget_title"] == "NorthStar Retail Assistant"

    env = _build_uvicorn_env(db_path, mode="deterministic")
    decoded = jwt.decode(
        seeded["northstar"]["token"],
        env["SECRET_KEY"],
        algorithms=["HS256"],
    )
    assert decoded["sub"] == "eval_a@northstar.com"
    assert decoded["tenant_id"] == seeded["northstar"]["tenant_id"]
    assert seeded["northstar"]["database_id"] > 0
    assert (tmp_path / "sqlite_dbs" / "p5_eval.sqlite").is_file()
    assert env["ENVIRONMENT"] == "test"
    assert env.get("REDIS_URL", "") == ""


def test_run_track2_sse_streams_fails_on_error_event_and_zero_tokens():
    import asyncio
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from benchmarks.pillars.pillar5_concurrency import _run_track2_sse_streams

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if "err" in body:
                self.wfile.write(b'data: {"type": "error", "error": "provider failed"}\n\n')
            else:
                self.wfile.write(b'data: {"done": true}\n\n')

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        timings, cases = asyncio.run(
            _run_track2_sse_streams(
                f"http://127.0.0.1:{port}",
                {"token": "dummy"},
                prompts=("err prompt", "empty prompt"),
            )
        )
    finally:
        server.shutdown()
        server.server_close()

    assert timings == []
    assert len(cases) == 2
    assert all(not c.passed for c in cases)
    assert "provider failed" in (cases[0].failure_reason or "")
    assert "Zero content token" in (cases[1].failure_reason or "")
