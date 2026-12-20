"""Pillar 5: Isolated Uvicorn Subprocess Concurrency, TTFT & Audit Trap #4."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
import jwt

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from services.eval_comparators import compute_percentile  # noqa: E402

from benchmarks.models import (  # noqa: E402
    AuditTrapResult,
    CaseResult,
    PillarResult,
)

# Test hook: tests may monkeypatch this to inject a fake/failing subprocess command.
_UVICORN_CMD_OVERRIDE: Optional[Sequence[str]] = None

AUDIT_TRAP_4_NAME = "Post-Stream UI Freeze Time"
POST_STREAM_FREEZE_LIMIT_S = 2.0
FAQ_CACHE_P95_LIMIT_MS = 150.0
DEFAULT_DETERMINISTIC_DURATION_S = 15
DEFAULT_FULL_DURATION_S = 120

_TOKEN_KEYS = ("token", "delta", "chunk", "text", "content")
_TERMINAL_EVENT_TYPES = {"done", "complete", "end", "error"}
_DEFAULT_EVAL_SECRET_KEY = "eval-pillar5-secret-key-not-for-prod"
_DEFAULT_EVAL_WIDGET_HMAC_SECRET = "eval-pillar5-widget-hmac-secret"


def _run_async(coro: Any) -> Any:
    """Execute an async coroutine safely whether or not an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _ensure_eval_secrets() -> Tuple[str, str]:
    """Ensure deterministic SECRET_KEY and WIDGET_HMAC_SECRET are set in os.environ."""
    secret = (os.environ.get("SECRET_KEY") or "").strip() or _DEFAULT_EVAL_SECRET_KEY
    hmac_secret = (
        (os.environ.get("WIDGET_HMAC_SECRET") or "").strip()
        or _DEFAULT_EVAL_WIDGET_HMAC_SECRET
    )
    os.environ["SECRET_KEY"] = secret
    os.environ["WIDGET_HMAC_SECRET"] = hmac_secret
    return secret, hmac_secret


def _is_token_payload(payload: Dict[str, Any]) -> bool:
    if payload.get("done") is True:
        return False
    evt_type = str(payload.get("type") or "").strip().lower()
    if evt_type in _TERMINAL_EVENT_TYPES:
        return False
    for key in _TOKEN_KEYS:
        val = payload.get(key)
        if isinstance(val, str) and val != "":
            return True
    return False


def _inspect_sse_events(
    events: Sequence[Tuple[float, str]],
) -> Tuple[Optional[str], int]:
    """Return (error_message, token_count) for a captured SSE event sequence."""
    token_count = 0
    for _, raw_line in events:
        line = (raw_line or "").strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("event:") or line.startswith("id:") or line.startswith("retry:"):
            continue
        payload_str = line[5:].strip() if line.startswith("data:") else line
        if not payload_str or payload_str == "[DONE]":
            continue
        try:
            parsed = json.loads(payload_str)
        except (ValueError, TypeError):
            if line.startswith("data:"):
                token_count += 1
            continue
        if isinstance(parsed, dict):
            evt_type = str(parsed.get("type") or "").strip().lower()
            err_val = parsed.get("error")
            if evt_type == "error" or (err_val is not None and str(err_val).strip() != ""):
                msg = str(
                    err_val or parsed.get("detail") or parsed.get("message") or "SSE error event"
                )
                return msg, token_count
            if _is_token_payload(parsed):
                token_count += 1
    return None, token_count


def measure_sse_stream_timings(
    events: Sequence[Tuple[float, str]],
) -> Dict[str, float]:
    """Measure TTFT, last-token timestamp, post-stream freeze, and total duration from SSE lines."""
    total_s = 0.0
    first_token_s: Optional[float] = None
    last_token_s: Optional[float] = None

    for raw_elapsed, raw_line in events:
        elapsed = max(0.0, float(raw_elapsed))
        if elapsed > total_s:
            total_s = elapsed

        line = (raw_line or "").strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("event:") or line.startswith("id:") or line.startswith("retry:"):
            continue

        payload_str = line[5:].strip() if line.startswith("data:") else line
        if not payload_str or payload_str == "[DONE]":
            continue

        is_token = False
        try:
            parsed = json.loads(payload_str)
            if isinstance(parsed, dict):
                is_token = _is_token_payload(parsed)
        except (ValueError, TypeError):
            is_token = line.startswith("data:")

        if is_token:
            if first_token_s is None:
                first_token_s = elapsed
            last_token_s = elapsed

    effective_ttft = first_token_s if first_token_s is not None else total_s
    effective_last = last_token_s if last_token_s is not None else effective_ttft
    freeze = max(0.0, total_s - (last_token_s if last_token_s is not None else total_s))

    return {
        "ttft_s": round(effective_ttft, 4),
        "last_token_s": round(effective_last, 4),
        "post_stream_freeze_s": round(freeze, 4),
        "total_s": round(total_s, 4),
    }


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _terminate_process(proc: subprocess.Popen) -> None:
    """Cleanly terminate a subprocess with wait() and kill() fallback."""
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    finally:
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass


def _build_uvicorn_env(db_path: Path, mode: str) -> Dict[str, str]:
    resolved_db = db_path.resolve()
    if ".." in resolved_db.parts:
        raise ValueError(f"Unsafe SQLite path: {resolved_db}")

    secret, hmac_secret = _ensure_eval_secrets()
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{resolved_db.as_posix()}"
    env["ENVIRONMENT"] = "test"
    env["ENABLE_DEV_STARTUP_DDL"] = "true"
    env["SECRET_KEY"] = secret
    env["WIDGET_HMAC_SECRET"] = hmac_secret
    if not (os.environ.get("REDIS_URL") or "").strip():
        env["REDIS_URL"] = ""
    if mode == "full":
        env["LLM_PROVIDER_ORDER"] = "azure"
        env["LLM_FAST_PROVIDER_ORDER"] = "azure"
    return env


def launch_isolated_uvicorn(
    workdir: Path,
    *,
    port: int,
    mode: str,
    startup_timeout_s: float = 20.0,
) -> subprocess.Popen:
    """Launch an isolated Uvicorn subprocess and poll health until ready or fail fast."""
    resolved_workdir = Path(workdir).resolve()
    resolved_workdir.mkdir(parents=True, exist_ok=True)
    db_path = (resolved_workdir / "pillar5_eval.db").resolve()
    env = _build_uvicorn_env(db_path, mode)

    if _UVICORN_CMD_OVERRIDE is not None:
        cmd = list(_UVICORN_CMD_OVERRIDE)
    else:
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ]

    log_path = (resolved_workdir / "uvicorn.log").resolve()
    log_fh = log_path.open("w+", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_BACKEND_DIR),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except Exception:
        log_fh.close()
        raise
    log_fh.close()

    deadline = time.monotonic() + startup_timeout_s
    health_urls = (
        f"http://127.0.0.1:{port}/health/live",
        f"http://127.0.0.1:{port}/health",
    )

    with httpx.Client(timeout=1.0) as client:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                try:
                    stderr_text = log_path.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    stderr_text = ""
                _terminate_process(proc)
                raise RuntimeError(
                    f"Uvicorn exited early with code {proc.returncode}: "
                    f"{(stderr_text or '').strip()}"
                )
            for url in health_urls:
                try:
                    resp = client.get(url)
                    if resp.status_code == 200:
                        return proc
                except httpx.RequestError:
                    pass
            time.sleep(0.2)

    _terminate_process(proc)
    raise RuntimeError(
        f"Uvicorn failed to become healthy on 127.0.0.1:{port} within {startup_timeout_s}s"
    )


def _seed_isolated_eval_db(db_path: Path) -> Dict[str, Any]:
    """Create isolated WAL-mode SQLite schema and seed two tenants for concurrency probes."""
    resolved_db = db_path.resolve()
    resolved_db.parent.mkdir(parents=True, exist_ok=True)

    # Enable WAL mode for concurrent reads/writes under Uvicorn load.
    conn = sqlite3.connect(str(resolved_db))
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.commit()
    finally:
        conn.close()

    eval_sqlite_path = (resolved_db.parent / "sqlite_dbs" / "p5_eval.sqlite").resolve()
    eval_sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    eval_conn = sqlite3.connect(str(eval_sqlite_path))
    try:
        eval_conn.execute(
            "CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, region TEXT NOT NULL, total_amount REAL NOT NULL)"
        )
        eval_conn.execute("DELETE FROM orders")
        eval_conn.executemany(
            "INSERT INTO orders (id, region, total_amount) VALUES (?, ?, ?)",
            [(1, "APAC", 1000.0), (2, "AMER", 2500.0), (3, "EMEA", 1500.0)],
        )
        eval_conn.commit()
    finally:
        eval_conn.close()

    secret, _ = _ensure_eval_secrets()

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import auth as auth_mod
    import models as orm_models
    from database import Base

    engine = create_engine(
        f"sqlite:///{resolved_db.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    try:
        seeded: Dict[str, Any] = {}
        specs = [
            ("northstar", "NorthStar Retail", "eval_a@northstar.com", "pk_live_p5_northstar"),
            ("cloudpulse", "CloudPulse SaaS", "eval_b@cloudpulse.com", "pk_live_p5_cloudpulse"),
        ]
        for slug, name, email, pub_key in specs:
            tenant = orm_models.Tenant(name=name, status="active")
            db.add(tenant)
            db.flush()

            user = orm_models.User(
                email=email,
                full_name=f"{name} Eval User",
                hashed_password=auth_mod.get_password_hash("EvalPassword123!"),
                role="Admin",
                is_active=True,
                is_verified=True,
                tenant_id=tenant.id,
            )
            db.add(user)
            db.flush()

            cfg = orm_models.ChatbotConfig(
                tenant_id=tenant.id,
                widget_title=f"{name} Assistant",
                greeting_message=f"Welcome to {name}!",
            )
            db.add(cfg)

            wkey = orm_models.WidgetKey(
                tenant_id=tenant.id,
                name=f"{name} Eval Widget",
                public_key=pub_key,
                allowed_origins=["http://127.0.0.1", "http://localhost"],
                enabled=True,
            )
            db.add(wkey)

            db_conn = orm_models.DatabaseConnection(
                tenant_id=tenant.id,
                name=f"{slug}_eval_ops",
                db_type="sqlite",
                database=str(eval_sqlite_path),
                description="Pillar 5 isolated SQLite database for Track 2 SSE + grounding",
                status="connected",
            )
            db.add(db_conn)
            db.flush()

            doc = orm_models.Document(
                tenant_id=tenant.id,
                name=f"{slug}_operations_sla_2026.pdf",
                file_type="pdf",
                size=2048,
                status="Completed",
                embeddings_count=2,
                total_pages=1,
                pages_processed=1,
                progress=1.0,
                progress_step="completed",
            )
            db.add(doc)
            db.flush()

            chunk_texts = (
                f"{name} Operations SLA 2026: AirCargo APAC base rate is $24.00/kg with a 3-day transit SLA, "
                f"and OceanLine APAC base rate is $4.20/kg with a 12-day transit SLA.",
                f"{name} Enterprise Support Policy: SEV1 incidents receive a 15-minute response SLA and "
                f"unopened returns are refunded within 3 business days after 48-hour QA inspection.",
            )
            for c_idx, c_text in enumerate(chunk_texts):
                db.add(
                    orm_models.DocumentChunk(
                        document_id=doc.id,
                        content=c_text,
                        chunk_index=c_idx,
                        page_number=1,
                        content_type="text",
                        hierarchy_level=1,
                    )
                )

            token = jwt.encode(
                {
                    "sub": email,
                    "tenant_id": int(tenant.id),
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=60),
                },
                secret,
                algorithm=auth_mod.ALGORITHM,
            )
            seeded[slug] = {
                "tenant_id": int(tenant.id),
                "email": email,
                "token": token,
                "public_key": pub_key,
                "widget_title": f"{name} Assistant",
                "database_id": int(db_conn.id),
            }
        db.commit()
        return seeded
    finally:
        db.close()
        engine.dispose()


def _sample_rss_mb(pid: int) -> Optional[float]:
    try:
        import psutil  # type: ignore

        proc = psutil.Process(pid)
        return round(proc.memory_info().rss / (1024.0 * 1024.0), 2)
    except Exception:
        return None


async def _run_track1_load(
    base_url: str,
    seeded: Dict[str, Any],
    *,
    concurrency: int,
    duration_s: int,
    server_pid: int,
) -> Dict[str, Any]:
    tenant_a = seeded["northstar"]
    tenant_b = seeded["cloudpulse"]

    all_latencies_ms: List[float] = []
    faq_latencies_ms: List[float] = []
    total_requests = 0
    errors = 0
    cross_tenant_bleed = 0
    peak_rss_mb: Optional[float] = _sample_rss_mb(server_pid)

    deadline = time.monotonic() + max(1, duration_s)

    async def worker(worker_idx: int) -> None:
        nonlocal total_requests, errors, cross_tenant_bleed, peak_rss_mb
        tenant = tenant_a if worker_idx % 2 == 0 else tenant_b
        other_tenant = tenant_b if worker_idx % 2 == 0 else tenant_a
        headers_auth = {"Authorization": f"Bearer {tenant['token']}"}
        headers_widget = {"Origin": "http://127.0.0.1"}

        async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
            step = 0
            while time.monotonic() < deadline:
                choice = step % 3
                step += 1
                t0 = time.perf_counter()
                try:
                    if choice == 0:
                        resp = await client.get("/health/live")
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        all_latencies_ms.append(elapsed_ms)
                        total_requests += 1
                        if resp.status_code != 200:
                            errors += 1
                    elif choice == 1:
                        resp = await client.get("/api/auth/me", headers=headers_auth)
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        all_latencies_ms.append(elapsed_ms)
                        total_requests += 1
                        if resp.status_code != 200:
                            errors += 1
                        else:
                            body = resp.json()
                            if body.get("tenant_id") != tenant["tenant_id"]:
                                cross_tenant_bleed += 1
                            if body.get("email") == other_tenant["email"]:
                                cross_tenant_bleed += 1
                    else:
                        resp = await client.get(
                            f"/api/widget/config?key={tenant['public_key']}",
                            headers=headers_widget,
                        )
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        all_latencies_ms.append(elapsed_ms)
                        faq_latencies_ms.append(elapsed_ms)
                        total_requests += 1
                        if resp.status_code != 200:
                            errors += 1
                        else:
                            body = resp.json()
                            if body.get("widget_title") == other_tenant["widget_title"]:
                                cross_tenant_bleed += 1
                except httpx.RequestError:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    all_latencies_ms.append(elapsed_ms)
                    total_requests += 1
                    errors += 1

                if step % 10 == 0:
                    rss = _sample_rss_mb(server_pid)
                    if rss is not None and (peak_rss_mb is None or rss > peak_rss_mb):
                        peak_rss_mb = rss
                await asyncio.sleep(0.01)

    await asyncio.gather(*(worker(i) for i in range(max(1, concurrency))))

    error_rate = round(errors / total_requests, 4) if total_requests > 0 else 1.0
    return {
        "total_requests": total_requests,
        "errors": errors,
        "error_rate": error_rate,
        "widget_config_p95_ms": compute_percentile(faq_latencies_ms, 95),
        "p95_latency_ms": compute_percentile(all_latencies_ms, 95),
        "cross_tenant_bleed": cross_tenant_bleed,
        "peak_rss_mb": peak_rss_mb,
    }


async def _run_track2_sse_streams(
    base_url: str,
    tenant: Dict[str, Any],
    prompts: Sequence[str] = (
        "What is the total revenue in orders?",
        "List the total order amount by region from orders.",
    ),
) -> Tuple[List[Dict[str, float]], List[CaseResult]]:
    timings_list: List[Dict[str, float]] = []
    cases: List[CaseResult] = []
    headers = {
        "Authorization": f"Bearer {tenant['token']}",
        "Accept": "text/event-stream",
    }

    async with httpx.AsyncClient(base_url=base_url, timeout=60.0) as client:
        for idx, prompt in enumerate(prompts, start=1):
            events: List[Tuple[float, str]] = []
            t0 = time.perf_counter()
            error_msg: Optional[str] = None
            try:
                payload: Dict[str, Any] = {
                    "query": prompt,
                    "source_preference": "database",
                    "stream": True,
                }
                if tenant.get("database_id") is not None:
                    payload["database_id"] = int(tenant["database_id"])
                async with client.stream(
                    "POST",
                    "/api/chat",
                    json=payload,
                    headers=headers,
                ) as resp:
                    if resp.status_code != 200:
                        error_msg = f"HTTP {resp.status_code}"
                    else:
                        async for line in resp.aiter_lines():
                            events.append((time.perf_counter() - t0, line))
            except httpx.RequestError as exc:
                error_msg = str(exc) or type(exc).__name__

            if error_msg is None and events:
                stream_error, token_count = _inspect_sse_events(events)
                if stream_error is not None or token_count == 0:
                    reason = stream_error or "Zero content token chunks received in SSE stream"
                    cases.append(
                        CaseResult(
                            case_id=f"P5-SSE-{idx:02d}",
                            pillar=5,
                            question=prompt,
                            actual_answer=reason,
                            expected_answer="200 OK SSE stream with content tokens",
                            passed=False,
                            latency_s=round(time.perf_counter() - t0, 4),
                            failure_reason=reason,
                        )
                    )
                else:
                    t = measure_sse_stream_timings(events)
                    timings_list.append(t)
                    passed = t["post_stream_freeze_s"] <= POST_STREAM_FREEZE_LIMIT_S
                    cases.append(
                        CaseResult(
                            case_id=f"P5-SSE-{idx:02d}",
                            pillar=5,
                            question=prompt,
                            actual_answer=f"ttft={t['ttft_s']}s, freeze={t['post_stream_freeze_s']}s",
                            expected_answer=f"post_stream_freeze_s <= {POST_STREAM_FREEZE_LIMIT_S}s",
                            passed=passed,
                            latency_s=t["total_s"],
                            failure_reason=None if passed else "Post-stream UI freeze exceeded 2.0s",
                            metadata=t,
                        )
                    )
            else:
                cases.append(
                    CaseResult(
                        case_id=f"P5-SSE-{idx:02d}",
                        pillar=5,
                        question=prompt,
                        actual_answer=error_msg or "empty stream",
                        expected_answer="200 OK SSE stream",
                        passed=False,
                        latency_s=round(time.perf_counter() - t0, 4),
                        failure_reason=error_msg or "Empty SSE stream",
                    )
                )

    return timings_list, cases


def run_pillar5(
    workdir: Path,
    *,
    mode: str = "deterministic",
    concurrency: int = 10,
    duration_s: Optional[int] = None,
) -> PillarResult:
    """Run Pillar 5: isolated Uvicorn concurrency, TTFT & Audit Trap #4."""
    resolved_workdir = Path(workdir).resolve()
    resolved_workdir.mkdir(parents=True, exist_ok=True)
    db_path = (resolved_workdir / "pillar5_eval.db").resolve()
    seeded = _seed_isolated_eval_db(db_path)

    effective_duration = (
        duration_s
        if duration_s is not None
        else (DEFAULT_FULL_DURATION_S if mode == "full" else DEFAULT_DETERMINISTIC_DURATION_S)
    )
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    proc = launch_isolated_uvicorn(resolved_workdir, port=port, mode=mode)
    try:
        track1 = _run_async(
            _run_track1_load(
                base_url,
                seeded,
                concurrency=concurrency,
                duration_s=effective_duration,
                server_pid=proc.pid,
            )
        )

        sse_timings: List[Dict[str, float]] = []
        cases: List[CaseResult] = [
            CaseResult(
                case_id="P5-LOAD-01",
                pillar=5,
                question=f"Concurrent platform load ({concurrency} workers, {effective_duration}s)",
                actual_answer=(
                    f"requests={track1['total_requests']}, "
                    f"error_rate={track1['error_rate']}, "
                    f"widget_config_p95={track1['widget_config_p95_ms']}ms, "
                    f"bleed={track1['cross_tenant_bleed']}"
                ),
                expected_answer="error_rate<=0.01, cross_tenant_bleed==0",
                passed=(
                    track1["total_requests"] > 0
                    and track1["error_rate"] <= 0.01
                    and track1["cross_tenant_bleed"] == 0
                ),
                latency_s=round(track1["p95_latency_ms"] / 1000.0, 4),
                metadata=track1,
            )
        ]

        ttft_s: Optional[float] = None
        post_stream_freeze_s: Optional[float] = None
        uncached_p95_s: Optional[float] = None

        if mode == "full":
            sse_timings, sse_cases = _run_async(
                _run_track2_sse_streams(base_url, seeded["northstar"])
            )
            cases.extend(sse_cases)
            if sse_timings:
                ttft_s = compute_percentile([t["ttft_s"] for t in sse_timings], 95)
                post_stream_freeze_s = max(
                    t["post_stream_freeze_s"] for t in sse_timings
                )
                uncached_p95_s = compute_percentile(
                    [t["total_s"] for t in sse_timings], 95
                )
                trap_passed = post_stream_freeze_s <= POST_STREAM_FREEZE_LIMIT_S
                trap4 = AuditTrapResult(
                    trap_id=4,
                    name=AUDIT_TRAP_4_NAME,
                    status="PASS" if trap_passed else "FAIL",
                    details=(
                        f"Max post-stream freeze {post_stream_freeze_s}s "
                        f"(limit {POST_STREAM_FREEZE_LIMIT_S}s)."
                    ),
                    evidence={
                        "ttft_s": ttft_s,
                        "post_stream_freeze_s": post_stream_freeze_s,
                        "uncached_p95_s": uncached_p95_s,
                        "streams_measured": len(sse_timings),
                    },
                )
            else:
                trap4 = AuditTrapResult(
                    trap_id=4,
                    name=AUDIT_TRAP_4_NAME,
                    status="FAIL",
                    details="No SSE streams completed successfully in full mode.",
                    evidence={"streams_measured": 0},
                )
        else:
            trap4 = AuditTrapResult(
                trap_id=4,
                name=AUDIT_TRAP_4_NAME,
                status="SKIPPED",
                details="Skipped in deterministic mode (requires live-LLM SSE streams in --mode full).",
                evidence={"post_stream_freeze_s": None},
            )
    finally:
        _terminate_process(proc)

    passed_all = (
        track1["total_requests"] > 0
        and track1["error_rate"] <= 0.01
        and track1["cross_tenant_bleed"] == 0
        and (mode != "full" or trap4.status == "PASS")
    )
    status = "PASS" if passed_all else "FAIL"

    return PillarResult(
        pillar=5,
        name="Isolated Uvicorn Subprocess Concurrency, TTFT & Audit Trap #4",
        status=status,
        metrics={
            "mode": mode,
            "concurrency": concurrency,
            "duration_s": effective_duration,
            "total_requests": track1["total_requests"],
            "error_rate": track1["error_rate"],
            "widget_config_p95_ms": track1["widget_config_p95_ms"],
            "p95_latency_ms": track1["p95_latency_ms"],
            "cross_tenant_bleed": track1["cross_tenant_bleed"],
            "peak_rss_mb": track1["peak_rss_mb"],
            "ttft_s": ttft_s,
            "post_stream_freeze_s": post_stream_freeze_s,
            "uncached_p95_s": uncached_p95_s,
            "audit_trap_4": trap4.to_dict(),
        },
        cases=cases,
        summary=(
            f"Pillar 5 [{status}]: requests={track1['total_requests']}, "
            f"error_rate={track1['error_rate']}, "
            f"widget_config_p95_ms={track1['widget_config_p95_ms']}ms, "
            f"cross_tenant_bleed={track1['cross_tenant_bleed']}, "
            f"Audit Trap #4={trap4.status}"
        ),
    )
