"""Live Docker Compose recovery & durable S3/MinIO storage verification suite (T2-04).

Gated by RUN_LIVE_DOCKER_TESTS=1 so offline CI and local pytest runs skip it cleanly.
"""
import io
import os
import subprocess
import time
import uuid

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_DOCKER_TESTS") != "1",
    reason="Live Docker Compose verification: set RUN_LIVE_DOCKER_TESTS=1",
)

BASE_URL = os.getenv("LIVE_API_BASE_URL", "http://localhost:8000").rstrip("/")
ADMIN_EMAIL = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@dataspeak.ai")
ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD", "AdminPassword123!")


def _compose_env() -> dict:
    """Strip tests/conftest.py overrides so docker compose subprocesses keep container defaults."""
    env = os.environ.copy()
    for key in (
        "ENVIRONMENT",
        "SECRET_KEY",
        "WIDGET_HMAC_SECRET",
        "DATABASE_URL",
        "REDIS_URL",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "EMBEDDING_WARMUP",
    ):
        env.pop(key, None)
    env.setdefault("CELERY_VISIBILITY_TIMEOUT", "15")
    return env


def _wait_for_ready(timeout_seconds: int = 120) -> dict:
    deadline = time.time() + timeout_seconds
    last_error = None
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{BASE_URL}/health/ready", timeout=5.0)
            if resp.status_code == 200:
                return resp.json()
            last_error = f"HTTP {resp.status_code}: {resp.text}"
        except Exception as exc:
            last_error = str(exc)
        time.sleep(2)
    raise AssertionError(f"/health/ready did not return 200 within {timeout_seconds}s: {last_error}")


def _login_admin() -> str:
    resp = httpx.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=10.0,
    )
    assert resp.status_code == 200, f"Admin login failed: {resp.status_code} {resp.text}"
    token = resp.json().get("access_token")
    assert token, "Missing access_token in login response"
    return token


def _wait_for_document_completed(doc_id: int, headers: dict, timeout_seconds: int = 120) -> dict:
    deadline = time.time() + timeout_seconds
    last_status = None
    while time.time() < deadline:
        resp = httpx.get(
            f"{BASE_URL}/api/documents/{doc_id}/status",
            headers=headers,
            timeout=10.0,
        )
        assert resp.status_code == 200, f"Status poll failed: {resp.status_code} {resp.text}"
        data = resp.json()
        last_status = data
        if data.get("status") == "Completed":
            return data
        if data.get("status") == "Failed":
            raise AssertionError(f"Document {doc_id} failed ingestion: {data}")
        time.sleep(2)
    raise AssertionError(f"Document {doc_id} did not reach Completed within {timeout_seconds}s: {last_status}")


def test_1_health_live_and_ready():
    """Verify /health/live (200) and /health/ready (200 with all checks ok, including s3)."""
    live_resp = httpx.get(f"{BASE_URL}/health/live", timeout=5.0)
    assert live_resp.status_code == 200
    assert live_resp.json() == {"status": "alive"}

    ready_body = _wait_for_ready(timeout_seconds=120)
    assert ready_body["status"] == "ready"
    checks = ready_body["checks"]
    for key in ("database", "migrations", "redis", "storage", "embeddings"):
        assert key in checks, f"Missing check '{key}' in /health/ready"
        assert checks[key]["ok"] is True, f"Check '{key}' not ok: {checks[key]}"
    assert "s3" in checks["storage"]["detail"].lower(), f"Expected S3 storage backend, got: {checks['storage']}"


def test_2_rag_upload_worker_ingest_and_api_search_via_minio():
    """Upload RAG doc -> Celery worker ingests -> API searches grounded citation via MinIO."""
    _wait_for_ready(timeout_seconds=120)
    token = _login_admin()
    headers = {"Authorization": f"Bearer {token}"}

    marker = f"DATASPEAK_TRACK2_MARKER_{uuid.uuid4().hex[:10]}"
    filename = f"track2_rag_{uuid.uuid4().hex[:8]}.txt"
    content = (
        f"Quarterly Operations Brief.\n"
        f"The verified deployment token for this cluster is {marker}.\n"
        f"All index artifacts are synchronized through MinIO object storage without shared volumes.\n"
    ).encode("utf-8")

    upload_resp = httpx.post(
        f"{BASE_URL}/api/documents/upload",
        headers=headers,
        files={"file": (filename, io.BytesIO(content), "text/plain")},
        data={"chunk_size": "512", "chunk_overlap": "50", "chunking_strategy": "fixed"},
        timeout=30.0,
    )
    assert upload_resp.status_code == 200, f"Document upload failed: {upload_resp.status_code} {upload_resp.text}"
    doc_id = upload_resp.json()["id"]

    status_data = _wait_for_document_completed(doc_id, headers, timeout_seconds=120)
    assert status_data["status"] == "Completed"

    search_resp = httpx.post(
        f"{BASE_URL}/api/documents/search",
        headers=headers,
        json={"query": marker, "top_k": 5, "synthesize": True, "document_ids": [doc_id]},
        timeout=30.0,
    )
    assert search_resp.status_code == 200, f"Document search failed: {search_resp.status_code} {search_resp.text}"
    body = search_resp.json()
    results = body.get("results", [])
    assert len(results) >= 1, f"Expected at least 1 search result, got: {body}"
    assert any(marker in r.get("content", "") for r in results), f"Marker not found in results: {results}"
    assert any(r.get("metadata", {}).get("source") == filename for r in results), f"Source mismatch: {results}"
    assert f"[Source: {filename}]" in (body.get("answer") or ""), f"Missing grounded citation in answer: {body}"


def test_3_dataset_survives_api_restart_via_minio():
    """Upload CSV dataset -> restart api container -> verify /health/ready and dataset rows."""
    _wait_for_ready(timeout_seconds=120)
    token = _login_admin()
    headers = {"Authorization": f"Bearer {token}"}

    csv_name = f"track2_dataset_{uuid.uuid4().hex[:8]}.csv"
    csv_bytes = b"region,revenue,units\nNorth,1250.50,10\nSouth,980.25,8\n"

    upload_resp = httpx.post(
        f"{BASE_URL}/api/files/upload-dataset",
        headers=headers,
        files={"file": (csv_name, io.BytesIO(csv_bytes), "text/csv")},
        timeout=30.0,
    )
    assert upload_resp.status_code in (200, 201), f"Dataset upload failed: {upload_resp.status_code} {upload_resp.text}"
    dataset_id = upload_resp.json()["id"]

    restart_res = subprocess.run(
        ["docker", "compose", "restart", "api"],
        env=_compose_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert restart_res.returncode == 0, f"docker compose restart api failed: {restart_res.stderr}"

    _wait_for_ready(timeout_seconds=120)

    rows_resp = httpx.get(
        f"{BASE_URL}/api/files/{dataset_id}/data",
        headers=headers,
        timeout=30.0,
    )
    assert rows_resp.status_code == 200, f"Dataset rows fetch failed after restart: {rows_resp.status_code} {rows_resp.text}"
    rows = rows_resp.json()
    assert len(rows) == 2
    assert rows[0]["region"] == "North"
    assert rows[1]["region"] == "South"


def test_4_sigkill_worker_recovery_and_reconcile_zero_drift():
    """Kill worker mid-task with SIGKILL -> restart -> verify completion & 0 drift."""
    _wait_for_ready(timeout_seconds=120)
    token = _login_admin()
    headers = {"Authorization": f"Bearer {token}"}

    marker = f"DATASPEAK_SIGKILL_RECOVERY_{uuid.uuid4().hex[:10]}"
    filename = f"track2_recovery_{uuid.uuid4().hex[:8]}.txt"
    content = (
        f"Resilience Verification Document.\n"
        f"Recovery token: {marker}.\n"
        f"Celery task_reject_on_worker_lost and visibility timeout redeliver interrupted jobs.\n"
    ).encode("utf-8")

    upload_resp = httpx.post(
        f"{BASE_URL}/api/documents/upload",
        headers=headers,
        files={"file": (filename, io.BytesIO(content), "text/plain")},
        data={"chunk_size": "512", "chunk_overlap": "50", "chunking_strategy": "fixed"},
        timeout=30.0,
    )
    assert upload_resp.status_code == 200, f"Document upload failed: {upload_resp.status_code} {upload_resp.text}"
    doc_id = upload_resp.json()["id"]

    kill_res = subprocess.run(
        ["docker", "compose", "kill", "-s", "SIGKILL", "worker"],
        env=_compose_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert kill_res.returncode == 0, f"docker compose kill worker failed: {kill_res.stderr}"

    up_res = subprocess.run(
        ["docker", "compose", "up", "-d", "--no-deps", "worker"],
        env=_compose_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert up_res.returncode == 0, f"docker compose up -d worker failed: {up_res.stderr}"

    status_data = _wait_for_document_completed(doc_id, headers, timeout_seconds=120)
    assert status_data["status"] == "Completed"

    reconcile_res = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "api",
            "python",
            "backend/scripts/reconcile_indexes.py",
            "--dry-run",
        ],
        env=_compose_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert reconcile_res.returncode == 0, f"reconcile_indexes.py failed: {reconcile_res.stderr}\n{reconcile_res.stdout}"
    stdout = reconcile_res.stdout
    assert "Stalled Processing Jobs: 0" in stdout, f"Expected 0 stalled jobs, got:\n{stdout}"
    assert "Orphan Upload Files: 0" in stdout, f"Expected 0 orphan upload files, got:\n{stdout}"
    assert "Stale Staging Directories: 0" in stdout, f"Expected 0 stale staging dirs, got:\n{stdout}"
    assert "[DRIFT]" not in stdout and "[STALLED JOB]" not in stdout, f"Unexpected drift reported:\n{stdout}"
