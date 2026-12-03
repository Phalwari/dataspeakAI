# Track 2 PR 1 — Durable S3 Storage, Stateless Containers & Multi-Worker Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement durable S3/MinIO/R2 object storage for documents, CSV/Excel datasets, and FAISS/BM25 index generations, containerize DataSpeakAI into a stateless multi-container Docker Compose stack with `/health/live` & `/health/ready` probes, and prove multi-worker Celery `SIGKILL` recovery to close `QA-NR2-20261019-EVIDENCE`.

**Architecture:** Introduce a `StorageAdapter` protocol with `LocalStorageAdapter` (default) and `S3StorageAdapter` (`boto3`) backing documents, datasets, and remote index generations with Redis-backed distributed tenant locking and atomic local cache hydration. Package FastAPI and Celery into one multi-stage Python 3.11 image with no shared local storage volumes in Compose, and expose non-blocking liveness/readiness probes.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, Celery 5.7, Redis 7, PostgreSQL 16, MinIO / S3 (`boto3`), FAISS, BM25, Docker / Docker Compose, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-track-2-pr1-durable-container-stack-design.md`

---

## Global Constraints

- `STORAGE_BACKEND=local` remains the default; all existing root `tests/` and `backend/tests/` offline suites must continue passing unchanged.
- No shared `storage/` or `vector_store/` volume between `api` and `worker` in `docker-compose.yml`.
- `/health/live` must return HTTP `200` with zero DB/Redis/storage/model I/O; `/health/ready` must cache verified Alembic head (`LAYOUT_CURRENT`) checks and redact any credentials in error details.
- Embedding warm-up must run asynchronously (background daemon thread) and respect both `EMBEDDING_WARMUP` (existing env var in `backend/routers/chat.py`) and `WARMUP_EMBEDDINGS_ON_STARTUP`.
- `CELERY_VISIBILITY_TIMEOUT` defaults to `1200`s (> `task_time_limit=900`s) in production, with `task_reject_on_worker_lost=True`; only the `T2-04` Compose recovery test overrides `CELERY_VISIBILITY_TIMEOUT=15`.
- Pin `boto3` (and transitive deps) in `backend/requirements.txt` and `backend/requirements.lock` for Python 3.11 reproducibility.

## Review Focus

1. **Legacy local paths on existing `Dataset.file_path` (`uploads/...`) and `Document.storage_key` (`storage/documents/...bin`) still materialize cleanly in `local` mode** -> pinned in Task 1 (`test_local_adapter_legacy_bin_and_dataset_fallback`) and Task 2 (`test_dataset_router_legacy_local_path`).
2. **Concurrent readers hitting a cold API container during S3 index hydration never observe a partial generation directory (atomic staging + rename)** -> pinned in Task 3 (`test_s3_generation_atomic_hydration_under_concurrency`).
3. **Unreachable S3/Redis/DB causes `/health/ready` to return `503` with redacted details while `/health/live` stays `200`** -> pinned in Task 4 (`test_health_ready_503_redacts_secrets_while_live_200`).
4. **Soft-deleted document or missing S3 object during Celery retry exits cleanly without infinite retries** -> pinned in Task 2 (`test_process_document_missing_s3_object_no_infinite_retry`).
5. **Stale Alembic revision or DB disconnect causes `/health/ready` to return `503` and recover to `200` once DB/head is valid** -> pinned in Task 4 (`test_health_ready_migration_drift_and_recovery`).

---

### Task 1: `StorageAdapter` Protocol, `S3StorageAdapter`, and `boto3` Pinning

**Files:**
- Modify: `backend/services/storage.py:1-61`
- Modify: `backend/requirements.txt`
- Modify: `backend/requirements.lock`
- Test: `tests/test_storage_adapter.py`

**Interfaces:**
- Consumes: `boto3`, `botocore.config.Config`, `os`, `shutil`, `tempfile`
- Produces:
  - `StorageAdapter(Protocol)` in `backend/services/storage.py` with methods:
    - `store_file(self, tenant_id: int, doc_id: int, source_path: str, sha256_hash: str, filename: Optional[str] = None) -> str`
    - `materialize_file(self, tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None, storage_key: Optional[str] = None) -> Optional[str]`
    - `get_file_path(self, tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None) -> Optional[str]`
    - `delete_file(self, tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None) -> bool`
    - `store_dataset_file(self, tenant_id: int, safe_filename: str, source_path: str) -> str`
    - `materialize_dataset_file(self, storage_key: str) -> Optional[str]`
    - `delete_dataset_file(self, storage_key: str) -> bool`
    - `put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None`
    - `get_bytes(self, key: str) -> Optional[bytes]`
    - `upload_directory(self, local_dir: str, prefix: str) -> None`
    - `download_directory(self, prefix: str, local_dir: str) -> bool`
    - `delete_prefix(self, prefix: str) -> int`
    - `list_prefixes(self, prefix: str) -> list[str]`
    - `health_check(self) -> tuple[bool, str]`
  - `LocalStorageAdapter`, `S3StorageAdapter`
  - `get_storage_service(reset: bool = False) -> StorageAdapter` and module-level proxy `storage_service`

- [ ] **Step 1: Write failing contract and fallback tests in `tests/test_storage_adapter.py`**

```python
def test_local_adapter_legacy_bin_and_dataset_fallback(tmp_path):
    from services.storage import LocalStorageAdapter
    adapter = LocalStorageAdapter(base_dir=str(tmp_path))
    legacy_doc = tmp_path / "documents" / "7" / "11_deadbeef.bin"
    legacy_doc.parent.mkdir(parents=True, exist_ok=True)
    legacy_doc.write_bytes(b"legacy-doc")
    assert adapter.materialize_file(7, 11, "deadbeef", filename="report.pdf") == str(legacy_doc)

    legacy_ds = tmp_path / "legacy_uploads" / "sales.csv"
    legacy_ds.parent.mkdir(parents=True, exist_ok=True)
    legacy_ds.write_text("a,b\n1,2\n", encoding="utf-8")
    assert adapter.materialize_dataset_file(str(legacy_ds)) == str(legacy_ds)
    assert adapter.health_check()[0] is True

def test_s3_adapter_documents_datasets_and_directories(tmp_path, monkeypatch):
    from services.storage import S3StorageAdapter, get_storage_service
    # Stub boto3 client in-memory and verify put_object/get_object/list_objects_v2/delete_objects/head_bucket
    # Assert store_file -> materialize_file -> delete_file
    # Assert store_dataset_file -> materialize_dataset_file -> delete_dataset_file
    # Assert upload_directory -> download_directory -> list_prefixes -> delete_prefix
    # Assert get_storage_service(reset=True) switches cleanly via STORAGE_BACKEND=s3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_storage_adapter.py -v`
Expected: FAIL (`ImportError` / `AttributeError` for `S3StorageAdapter`, `materialize_file`, `get_storage_service`).

- [ ] **Step 3: Pin `boto3` in `backend/requirements.txt` and `backend/requirements.lock`**

Add `boto3==1.37.38` (and its pinned transitive `botocore`, `jmespath`, `s3transfer` versions in `backend/requirements.lock` compatible with Python 3.11).

- [ ] **Step 4: Implement `StorageAdapter`, `LocalStorageAdapter`, `S3StorageAdapter`, and `get_storage_service` in `backend/services/storage.py`**

Implement `StorageAdapter` `Protocol`, extend `LocalStorageAdapter` with dataset, byte, directory, prefix, and `health_check()` methods, implement `S3StorageAdapter` using `boto3` (`S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`, `S3_FORCE_PATH_STYLE`, `STORAGE_CACHE_DIR`), and expose `get_storage_service(reset: bool = False)` plus a lazy proxy `storage_service` so existing callers (`from services.storage import storage_service`) work transparently and tests can reset backends cleanly.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_storage_adapter.py tests/test_nr2_2_b_ingestion_lifecycle.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/services/storage.py backend/requirements.txt backend/requirements.lock tests/test_storage_adapter.py
git commit -m "feat(storage): add StorageAdapter protocol and S3StorageAdapter with boto3 (T2-01)"
```

---

### Task 2: Wire RAG Documents, Celery Ingestion & CSV/Excel Datasets to `StorageAdapter`

**Files:**
- Modify: `backend/routers/documents.py:109-160,565-646`
- Modify: `backend/ingestion/task_queue.py:26-54`
- Modify: `backend/routers/files.py:37-104,139-177,210-235,295-407`
- Modify: `backend/routers/file_insights.py:46-104,130-306,338-437`
- Test: `tests/test_storage_routers.py`

**Interfaces:**
- Consumes: `storage_service` (`store_file`, `materialize_file`, `store_dataset_file`, `materialize_dataset_file`, `delete_dataset_file`) from `backend/services/storage.py`
- Produces:
  - Stateless `upload_document` / `retry_document_ingestion` / `_process_document` in `backend/routers/documents.py`
  - Stateless `process_document_task(self, document_id: int, file_path: str, tenant_id: int, chunk_size: int, chunk_overlap: int, strategy: str)` in `backend/ingestion/task_queue.py` (treats `file_path` as storage key or path, materializing via `storage_service.materialize_file`)
  - Stateless dataset upload/read/analyze/download/delete handlers in `backend/routers/files.py` and `backend/routers/file_insights.py`

- [ ] **Step 1: Write failing tests in `tests/test_storage_routers.py`**

```python
def test_dataset_router_legacy_local_path(tmp_path, db_session, auth_headers, monkeypatch):
    # Dataset with legacy local UPLOAD_DIR file_path still returns rows via materialize_dataset_file
    ...

def test_dataset_upload_and_read_via_s3_adapter(tmp_path, db_session, auth_headers, monkeypatch):
    # Upload CSV with S3StorageAdapter stub -> local temp deleted, dataset rows & quick-stats succeed after local temp removal
    ...

def test_process_document_missing_s3_object_no_infinite_retry(db_session, monkeypatch):
    # Calling _process_document when doc is soft-deleted or materialize_file returns None marks Failed (or exits cleanly for deleted) without raising transient retry error
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_storage_routers.py -v`
Expected: FAIL (handlers check `os.path.exists(dataset.file_path)` directly instead of `storage_service.materialize_dataset_file`).

- [ ] **Step 3: Update `backend/routers/documents.py` and `backend/ingestion/task_queue.py`**

In `_process_document`, resolve the readable local file via `storage_service.materialize_file(tenant_id, doc.id, doc.content_sha256 or "", filename=doc.name, storage_key=file_path or doc.storage_key)` if `not os.path.exists(file_path)`. If `materialize_file` returns `None`, mark `doc.status = "Failed"`, `doc.error_message = "Original document file not found in storage."` and return cleanly without raising a transient retry. In `retry_document_ingestion`, use `materialize_file` to verify object availability and pass `doc.storage_key or stored_path` to Celery/BackgroundTasks.

- [ ] **Step 4: Update `backend/routers/files.py` and `backend/routers/file_insights.py`**

In `upload_dataset`, stream to a temp file, validate with `pandas`, upload via `storage_service.store_dataset_file(current_user.tenant_id, safe_filename, tmp_path)`, save the returned storage key into `Dataset.file_path`, and unlink the temp file. Replace all `os.path.exists(dataset.file_path)` / direct `pd.read_csv(dataset.file_path)` / `FileResponse(path=dataset.file_path)` / `os.remove(dataset.file_path)` calls in `files.py` and `file_insights.py` with `storage_service.materialize_dataset_file(dataset.file_path)` and `storage_service.delete_dataset_file(dataset.file_path)`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_storage_routers.py tests/test_nr2_2_b_ingestion_lifecycle.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/routers/documents.py backend/ingestion/task_queue.py backend/routers/files.py backend/routers/file_insights.py tests/test_storage_routers.py
git commit -m "feat(storage): route documents and CSV/Excel datasets through StorageAdapter (T2-01)"
```

---

### Task 3: Stateless `IndexGenerationManager` (S3 Sync + Redis Lock) & Reconciler

**Files:**
- Modify: `backend/search/generation_manager.py:15-268`
- Modify: `backend/scripts/reconcile_indexes.py:59-202`
- Test: `tests/test_s3_generation_manager.py`

**Interfaces:**
- Consumes: `storage_service` (`put_bytes`, `get_bytes`, `upload_directory`, `download_directory`, `delete_prefix`, `list_prefixes`) from Task 1, `redis.Redis` when `REDIS_URL` or `CELERY_BROKER_URL` is configured
- Produces:
  - `RedisTenantLock` and `acquire_tenant_lock(tenant_id: int, model_slug: str, lock_path: str, timeout: float = 60.0)` in `backend/search/generation_manager.py`
  - S3-aware `IndexGenerationManager.get_active_generation_path() -> Tuple[str, bool]` and `build_and_publish_generation(...) -> str`
  - S3-aware `_reconcile_generation` / `reconcile_indexes` in `backend/scripts/reconcile_indexes.py`

- [ ] **Step 1: Write failing tests in `tests/test_s3_generation_manager.py`**

```python
def test_s3_generation_publish_and_cold_api_hydration(tmp_path, monkeypatch):
    # Worker IndexGenerationManager(base_dir=worker_cache) publishes gen_... to stub S3
    # Cold API IndexGenerationManager(base_dir=api_cache) calls get_active_generation_path() -> hydrates from S3 and returns valid path with index.faiss + bm25.pkl + manifest.json
    ...

def test_s3_generation_atomic_hydration_under_concurrency(tmp_path, monkeypatch):
    # Launch 8 concurrent threads calling get_active_generation_path() on a cold cache
    # Assert every thread receives a complete directory (index.faiss, index.pkl, bm25.pkl, manifest.json) with no FileNotFoundError/partial state
    ...

def test_redis_tenant_lock_used_when_configured_and_fallback_when_absent(tmp_path, monkeypatch):
    # Verify Redis lock acquire/release is invoked when REDIS_URL is set, and ProcessTenantLock is used when unset
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_s3_generation_manager.py -v`
Expected: FAIL (`IndexGenerationManager` does not sync with S3 or use Redis lock).

- [ ] **Step 3: Implement `RedisTenantLock` and S3 sync in `backend/search/generation_manager.py`**

Add `RedisTenantLock` (using `redis.from_url(redis_url).lock(f"dataspeak:gen_lock:{tenant_id}:{model_slug}", timeout=120, blocking_timeout=timeout)`) with fallback to `ProcessTenantLock` when Redis is unconfigured. In `IndexGenerationManager`:
- When `STORAGE_BACKEND=s3`:
  - `get_active_generation_path()` fetches `indexes/tenant_{tenant_id}_{model_slug}/active_generation.json` from `storage_service.get_bytes(...)`; if cached locally with `index.faiss`, returns cache path; otherwise downloads `indexes/tenant_{tenant_id}_{model_slug}/{gen_id}/` into a `.hydrating_{uuid}` temp dir and atomically `os.replace`s into `{tenant_dir}/{gen_id}`.
  - `build_and_publish_generation()` hydrates active generation if incremental, builds/validates in staging, uploads `{gen_id}/` to S3 first, publishes `active_generation.json` via `storage_service.put_bytes(...)`, updates local cache pointer, and prunes old generations (`keep=3`) both locally and in S3.

- [ ] **Step 4: Update `backend/scripts/reconcile_indexes.py`**

Update `_reconcile_generation` and `reconcile_indexes` to read `active_generation.json` and `manifest.json` via `get_active_generation_path()` / `storage_service` when `STORAGE_BACKEND=s3` so drift detection and repair work identically in containerized S3 mode.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_s3_generation_manager.py tests/test_nr2_readiness.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/search/generation_manager.py backend/scripts/reconcile_indexes.py tests/test_s3_generation_manager.py
git commit -m "feat(search): add S3 index generation sync and Redis tenant locking (T2-01, T2-04)"
```

---

### Task 4: Non-Blocking Embedding Warm-Up & Health Probes (`/health/live`, `/health/ready`)

**Files:**
- Modify: `backend/routers/chat.py:35-67`
- Modify: `backend/main.py:73-82,238-286`
- Test: `tests/test_health_probes.py`

**Interfaces:**
- Consumes: `storage_service.health_check()`, `scripts.schema_preflight.inspect_database_layout`, `database.engine`
- Produces:
  - `start_embedding_warmup_async() -> None` and `get_embedding_warmup_status() -> dict[str, Any]` in `backend/routers/chat.py`
  - `GET /health/live` and `GET /health/ready` endpoints in `backend/main.py`

- [ ] **Step 1: Write failing tests in `tests/test_health_probes.py`**

```python
def test_health_live_always_200(client):
    res = client.get("/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "alive"}

def test_health_ready_503_redacts_secrets_while_live_200(client, monkeypatch):
    # Mock storage health_check returning (False, "postgresql://user:supersecret@db:5432/app failed") or Redis failure
    # Assert /health/live == 200 and /health/ready == 503 with "supersecret" redacted from response body
    ...

def test_health_ready_migration_drift_and_recovery(client, monkeypatch):
    # First call: inspect_database_layout returns LAYOUT_LEGACY -> /health/ready returns 503
    # Second call: inspect_database_layout returns LAYOUT_CURRENT -> /health/ready returns 200 (and subsequent call uses cache)
    ...

def test_health_ready_respects_embedding_warmup_state(client, monkeypatch):
    # When warmup status is {"ok": False, "detail": "warming"} -> /health/ready returns 503
    # When warmup status flips to {"ok": True, "detail": "ready"} -> /health/ready returns 200
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_health_probes.py -v`
Expected: FAIL (404 on `/health/live` and `/health/ready`).

- [ ] **Step 3: Add async embedding warm-up state in `backend/routers/chat.py`**

Support both `WARMUP_EMBEDDINGS_ON_STARTUP` and `EMBEDDING_WARMUP` (default `false` under pytest, `true` in `ENVIRONMENT=production` or explicit `true`). Add `start_embedding_warmup_async()` (launches a daemon thread calling `get_embeddings()` and tracking `_warmup_state`: `not_required` | `warming` | `ready` | `failed`) and `get_embedding_warmup_status() -> dict[str, Any]`. Keep synchronous `warmup_embeddings()` intact for any direct callers.

- [ ] **Step 4: Implement `/health/live` and `/health/ready` in `backend/main.py`**

Switch `backend/main.py` startup from blocking `warmup_embeddings()` to `start_embedding_warmup_async()`. Add `GET /health/live` returning `{"status": "alive"}` and `GET /health/ready` checking:
1. `database`: `SELECT 1` via `engine.connect()`.
2. `migrations`: `inspect_database_layout(engine)` == `LAYOUT_CURRENT` (cached once verified; invalidated if DB check fails).
3. `redis`: `PING` via `REDIS_URL` / `CELERY_BROKER_URL` when set, else `{"ok": True, "detail": "not_configured"}`.
4. `storage`: `storage_service.health_check()`.
5. `embeddings`: `get_embedding_warmup_status()`.
Redact any `://user:pass@` substrings in error details using `redact_url` from `scripts.schema_preflight`. Return `200` when all checks `ok` else `503`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_health_probes.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/routers/chat.py backend/main.py tests/test_health_probes.py
git commit -m "feat(health): add non-blocking embedding warmup and /health/live + /health/ready probes (T2-03)"
```

---

### Task 5: Multi-Stage `Dockerfile`, `.dockerignore`, `docker-compose.yml`, and Celery Recovery Config

**Files:**
- Create: `Dockerfile`
- Create: `.dockerignore`
- Create: `docker-compose.yml`
- Modify: `backend/celery_app.py:1-22`
- Test: `tests/test_celery_recovery_config.py`

**Interfaces:**
- Consumes: `backend/requirements.txt`, `backend/main.py` (`/health/ready`), `backend/scripts/migrate.py`
- Produces:
  - `celery_app` with `task_reject_on_worker_lost=True` and `broker_transport_options={"visibility_timeout": int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "1200"))}`
  - Multi-stage `Dockerfile` and `docker-compose.yml` (`postgres`, `redis`, `minio`, `minio-init`, `api`, `worker`, `hf_cache`)

- [ ] **Step 1: Write failing tests in `tests/test_celery_recovery_config.py`**

```python
def test_celery_recovery_settings_and_visibility_timeout_override(monkeypatch):
    # Assert task_acks_late is True, task_reject_on_worker_lost is True
    # Default broker_transport_options["visibility_timeout"] == 1200 (> task_time_limit 900)
    # With CELERY_VISIBILITY_TIMEOUT=15, reloaded celery_app uses 15
    ...

def test_docker_compose_has_no_shared_storage_volumes():
    # Parse docker-compose.yml (or text/yaml check) and assert api and worker services do NOT mount shared storage/ or vector_store/ volumes
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_celery_recovery_config.py -v`
Expected: FAIL (`task_reject_on_worker_lost` False, `docker-compose.yml` missing).

- [ ] **Step 3: Update `backend/celery_app.py`**

Add `task_reject_on_worker_lost=True` and `broker_transport_options={"visibility_timeout": int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "1200"))}`.

- [ ] **Step 4: Create `Dockerfile`, `.dockerignore`, and `docker-compose.yml`**

- `Dockerfile`: Python 3.11-slim multi-stage build (builder installs `build-essential`, `libpq-dev`, compiles `backend/requirements.txt` into `/opt/venv`; runtime installs `libpq5`, `curl`, copies `/opt/venv` and `backend/`, creates `appuser`, sets `PATH="/opt/venv/bin:$PATH"`, `PYTHONPATH=/app/backend`).
- `.dockerignore`: excludes `.git`, `node_modules`, `dist`, `storage`, `vector_store`, `*.db`, `.venv`, `.trail`, `graft`, `.env`, `docs`.
- `docker-compose.yml`: defines `postgres` (`postgres:16-alpine`), `redis` (`redis:7-alpine`), `minio` (`minio/minio`), `minio-init` (`minio/mc` creating `dataspeak-storage`), `api` (runs `python backend/scripts/migrate.py upgrade && uvicorn backend.main:app --host 0.0.0.0 --port 8000`, `STORAGE_BACKEND=s3`, `WARMUP_EMBEDDINGS_ON_STARTUP=true`, healthcheck on `http://localhost:8000/health/ready`), and `worker` (`celery -A celery_app worker --loglevel=info --concurrency=2`, `STORAGE_BACKEND=s3`). Both `api` and `worker` mount only `hf_cache:/home/appuser/.cache/huggingface` (no shared `storage/` or `vector_store/`).

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_celery_recovery_config.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/celery_app.py Dockerfile .dockerignore docker-compose.yml tests/test_celery_recovery_config.py
git commit -m "feat(infra): add Dockerfile, Compose stack without shared volumes, and Celery recovery config (T2-02, T2-04)"
```

---

### Task 6: Live Docker Compose Recovery Suite & `QA-NR2-20261019-EVIDENCE` Closure

**Files:**
- Create: `tests/test_track2_live_docker.py`
- Create: `docs/reports/2026-12-03-qa-nr2-durable-stack-evidence.md`
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `docker-compose.yml`, `Dockerfile`, `/health/live`, `/health/ready`, `backend/scripts/reconcile_indexes.py`
- Produces: Live Docker verification suite (`RUN_LIVE_DOCKER_TESTS=1`) and `QA-NR2-20261019-EVIDENCE` report

- [ ] **Step 1: Write `tests/test_track2_live_docker.py` (gated by `RUN_LIVE_DOCKER_TESTS=1`)**

Write end-to-end pytest cases that:
1. Verify `http://localhost:8000/health/live` (`200`) and `/health/ready` (`200` with `s3`, `database`, `migrations`, `redis`, `embeddings` all `ok: true`).
2. Register/login user, upload a RAG document, wait for Celery worker ingestion to `Completed`, and verify chat/RAG search returns a grounded citation from the API container (proving MinIO index sync without shared disks).
3. Upload a CSV dataset, run `docker compose restart api`, wait for `/health/ready` `200`, and verify dataset rows/preview still succeed from MinIO.
4. Enqueue a document ingestion, issue `docker compose kill -s SIGKILL worker` mid-task, restart `worker` (with `CELERY_VISIBILITY_TIMEOUT=15` in the test Compose override), verify document reaches `Completed`, and run `docker compose exec -T api python backend/scripts/reconcile_indexes.py --dry-run` asserting 0 drift.

- [ ] **Step 2: Boot Docker Compose stack and run live verification**

Run:
```powershell
$env:CELERY_VISIBILITY_TIMEOUT="15"; docker compose up -d --build
$env:RUN_LIVE_DOCKER_TESTS="1"; python -m pytest tests/test_track2_live_docker.py -v
```
Expected: All 4 live container recovery tests PASS.

- [ ] **Step 3: Run full offline regression suite and Trail checks**

Run:
```powershell
python -m pytest tests -q
python -m pytest backend/tests -q
trail.cmd build --check
trail.cmd check
```
Expected: All suites exit `0` and `trail.cmd check` passes cleanly.

- [ ] **Step 4: Record `QA-NR2-20261019-EVIDENCE` and update `todo.md` + `CHANGELOG.md`**

Create `docs/reports/2026-12-03-qa-nr2-durable-stack-evidence.md` with exact commands and observed outputs from Step 2 & Step 3. Update `todo.md` (marking `T2-01`–`T2-04` and `QA-NR2-20261019-EVIDENCE` complete, leaving `T2-05`–`T2-07` ready for PR 2) and `CHANGELOG.md` (`[Unreleased]`).

- [ ] **Step 5: Tear down test Compose stack and commit**

```powershell
docker compose down -v
git add tests/test_track2_live_docker.py docs/reports/2026-12-03-qa-nr2-durable-stack-evidence.md todo.md CHANGELOG.md
git commit -m "test(track-2): verify live Compose recovery and close QA-NR2-20261019-EVIDENCE (T2-04)"
```
