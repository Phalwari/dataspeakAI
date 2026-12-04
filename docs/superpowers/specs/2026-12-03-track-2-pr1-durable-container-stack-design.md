# DataSpeakAI — Track 2 PR 1 Design: Durable S3 Storage, Stateless Containers & Multi-Worker Recovery

**Date:** 2026-12-03  
**Scope:** Track 2 — PR 1 (`T2-01` through `T2-04`)  
**Parent Plan:** [2026-12-03-next-phases-track-1-3-2-plan.md](../../plans/2026-12-03-next-phases-track-1-3-2-plan.md)  
**Pathway Mapping:** `NR-3.1-A` (`T01`–`T06`) & `QA-NR2-20261019-EVIDENCE`  
**Delivery Strategy:** Approach A — Two-PR Split (PR 1 proves stateless durability, containers, health probes, and Celery recovery locally on Docker + MinIO; PR 2 covers `T2-05`–`T2-07` cloud manifests, backup/restore runbook, and final `NR1`/`NR2`/`NR3` RC sign-off).

---

## 1. Intent & Why

DataSpeakAI's runtime currently assumes a single host filesystem:
- `backend/services/storage.py` only implements `LocalStorageAdapter`, storing uploaded RAG documents on local disk.
- `backend/search/generation_manager.py` writes immutable FAISS/BM25 generations and `active_generation.json` strictly to local `vector_store/` using local file locks (`ProcessTenantLock`).
- `backend/routers/files.py` and `backend/routers/file_insights.py` read/write CSV and Excel datasets directly against local `UPLOAD_DIR`.
- There is no `Dockerfile`, `docker-compose.yml`, or `/health/live` + `/health/ready` probe contract.

This prevents running stateless FastAPI API containers separately from Celery worker containers, causes data and index loss on ephemeral disks or container restarts, and leaves `QA-NR2-20261019-EVIDENCE` open.

**Why PR 1 first:** Proving stateless object storage (S3/MinIO/R2 parity), multi-container Docker Compose orchestration, readiness probes, and mid-flight Celery recovery locally closes `QA-NR2-20261019-EVIDENCE` without blocking on external cloud account provisioning.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **`T2-01` — Durable Object Storage (`STORAGE_BACKEND=local|s3`):** Introduce a `StorageAdapter` protocol and `S3StorageAdapter` (`boto3`, compatible with MinIO locally and Cloudflare R2 / AWS S3 in cloud) alongside `LocalStorageAdapter`, backing:
  1. Uploaded RAG documents (`backend/routers/documents.py`, `backend/ingestion/task_queue.py`).
  2. Immutable FAISS/BM25 index generations (`backend/search/generation_manager.py`, `backend/scripts/reconcile_indexes.py`).
  3. CSV/Excel datasets (`backend/routers/files.py`, `backend/routers/file_insights.py`).
- **`T2-02` — Stateless Container Stack:** Add a multi-stage Python 3.11 `Dockerfile`, `.dockerignore`, and `docker-compose.yml` running `api`, `worker` (Celery), `postgres` (16), `redis` (7), and `minio` + `minio-init` with **no shared local volume** between `api` and `worker` for `storage/` or `vector_store/`.
- **`T2-03` — Health & Readiness Probes:** Add `GET /health/live` (instant `200`) and `GET /health/ready` (`503` until PostgreSQL, Alembic `LAYOUT_CURRENT` head, Redis when configured, storage health check, and embedding model warm-up are ready, then `200`).
- **`T2-04` — Multi-Worker Recovery (`QA-NR2-20261019-EVIDENCE`):** Prove multi-worker Celery ingestion, mid-queue `SIGKILL` worker replacement, and API container restart against shared MinIO + Postgres + Redis with zero document/index loss and zero SQL-vs-index drift.

### Non-Goals (Deferred to PR 2)
- Cloud deployment manifests/configs (`render.yaml`, Hugging Face Docker Spaces single-container port-7860 packaging, live Neon/Upstash/R2/Vercel provisioning — `T2-05`).
- Backup/restore & Alembic upgrade/rollback rehearsal runbook (`T2-06`).
- Final `NR1`/`NR2`/`NR3` Release Candidate sign-off (`T2-07`).

### Anti-Goals
- Never break `STORAGE_BACKEND=local` as the default for local non-Docker development or break any of the existing offline test suites (`tests/` and `backend/tests/`).
- Never share a host bind-mount or shared Docker volume for `storage/` or `vector_store/` between `api` and `worker` in `docker-compose.yml` (that would mask statelessness bugs).
- Never block `/health/live` on downstream dependencies or model loading; never query `information_schema` on every `/health/ready` probe.

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **A — Two-PR Split** | PR 1 (`T2-01`–`T2-04`) builds & proves stateless S3/MinIO + Docker Compose + `/health/*` + Celery recovery locally. PR 2 (`T2-05`–`T2-07`) handles $0 cloud manifests, backup/restore runbook, and RC sign-off. | Two merge cycles, but smaller reviewable diffs and closes `QA-NR2` without waiting on cloud credentials. | **Selected** |
| **B — Single Full Track 2 PR** | Implement `T2-01`–`T2-07` in one branch/PR. | Fewer PRs, but mixes storage/RAG refactoring, Docker infra, cloud manifests, and ops runbooks in one large diff. | Rejected |
| **C — Live $0 Cloud Cutover Now** | Provision Neon, Upstash, Cloudflare R2, Vercel, and HF Spaces port-7860 packaging immediately. | Live public URL immediately, but blocks core durability work on external account setup and HF-specific single-container co-location. | Rejected |

---

## 4. Architecture & Component Design

### 4.1 Durable Storage Contract (`backend/services/storage.py`)

Define a `StorageAdapter` `Protocol` and factory `get_storage_service()` controlled by `STORAGE_BACKEND` (`local` default; `s3` for S3/MinIO/R2). Maintain module-level `storage_service` backed by the configured adapter (with lazy initialization or safe reconfiguration for tests).

#### Protocol Surface
- **RAG Documents:**
  - `store_file(tenant_id: int, doc_id: int, source_path: str, sha256_hash: str, filename: Optional[str] = None) -> str` — returns canonical storage key (`storage/documents/{tenant_id}/{doc_id}_{sha256}{ext}` locally or `documents/{tenant_id}/{doc_id}_{sha256}{ext}` in S3).
  - `materialize_file(tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None, storage_key: Optional[str] = None) -> Optional[str]` — returns a readable local file path (direct path in `local` mode; downloads to a local cache/temp directory in `s3` mode if not already cached).
  - `get_file_path(tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None) -> Optional[str]` — backward-compatible wrapper delegating to `materialize_file`.
  - `delete_file(tenant_id: int, doc_id: int, sha256_hash: str, filename: Optional[str] = None) -> bool`.
- **CSV / Excel Datasets (replacing direct `UPLOAD_DIR` I/O):**
  - `store_dataset_file(tenant_id: int, safe_filename: str, source_path: str) -> str` — stores dataset and returns canonical `storage_key` persisted in `models.Dataset.file_path`.
  - `materialize_dataset_file(storage_key: str) -> Optional[str]` — returns readable local path (handling legacy local `UPLOAD_DIR` paths seamlessly if present).
  - `delete_dataset_file(storage_key: str) -> bool`.
- **Object / Prefix Operations (for Index Generations):**
  - `put_bytes(key: str, data: bytes, content_type: str = "application/octet-stream") -> None`
  - `get_bytes(key: str) -> Optional[bytes]`
  - `upload_directory(local_dir: str, prefix: str) -> None`
  - `download_directory(prefix: str, local_dir: str) -> bool`
  - `delete_prefix(prefix: str) -> int`
  - `list_prefixes(prefix: str) -> list[str]`
- **Health Check:**
  - `health_check() -> tuple[bool, str]` — verifies local writable directory (`local`) or `head_bucket` (`s3`).

#### `S3StorageAdapter` Configuration
- Dependency: pin `boto3` (and transitive `botocore`/`s3transfer`/`jmespath`) in `backend/requirements.txt` and `backend/requirements.lock`.
- Environment variables:
  - `STORAGE_BACKEND`: `local` (default) | `s3`
  - `S3_ENDPOINT_URL`: e.g., `http://minio:9000` (MinIO) or `https://<account>.r2.cloudflarestorage.com` (R2); unset for AWS S3.
  - `S3_BUCKET`: bucket name (default `dataspeak-storage` in Compose).
  - `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY`
  - `S3_REGION`: default `us-east-1` (`auto` supported for R2).
  - `S3_FORCE_PATH_STYLE`: `true` for MinIO, `false`/default otherwise (sets `botocore.config.Config(s3={"addressing_style": "path"})`).
  - `STORAGE_CACHE_DIR`: container-local scratch/cache directory (defaults to `<tempdir>/dataspeak_cache`).

#### Dataset Router Updates (`backend/routers/files.py`, `backend/routers/file_insights.py`)
- `upload_dataset`: write incoming upload to a temp file, parse/validate with `pandas`, upload via `storage_service.store_dataset_file(...)`, persist returned key in `Dataset.file_path`, and remove temp file.
- `get_dataset_rows`, `analyze_for_template`, `download_dataset`, `get_ml_analysis`, `get_quick_stats`, `stream_ml_analysis`, `chat_with_dataset`, `delete_dataset`: materialize via `storage_service.materialize_dataset_file(dataset.file_path)` (and `delete_dataset_file` on delete) instead of assuming `os.path.exists(dataset.file_path)` on local disk. For `FileResponse` downloads of materialized S3 files, ensure cleanup or cache-backed path handling.

---

### 4.2 Stateless Index Generations & Distributed Locking (`backend/search/generation_manager.py`, `backend/scripts/reconcile_indexes.py`)

#### Distributed Tenant Lock
- Replace bare `ProcessTenantLock` usage in `IndexGenerationManager.build_and_publish_generation` with a composite `TenantGenerationLock`:
  - Always acquires the in-process `threading.Lock` (`get_tenant_generation_lock`).
  - When `REDIS_URL` (or `CELERY_BROKER_URL`) is configured, acquires a Redis distributed lock (`redis.lock.Lock` on `dataspeak:gen_lock:{tenant_id}:{model_slug}`, `timeout=120`, `blocking_timeout=60`).
  - Falls back to `ProcessTenantLock` when Redis is not configured (local dev/tests).

#### S3-Backed Generation Publish & Hydration
When `STORAGE_BACKEND=s3`:
1. **Publish (`build_and_publish_generation`):**
   - Remote prefix: `indexes/tenant_{tenant_id}_{model_slug}/`.
   - If incremental (`not full_rebuild`) and remote `active_generation.json` exists, hydrate the active generation into local cache first.
   - Build and validate `index.faiss`, `index.pkl`, `bm25.pkl`, and `manifest.json` in local staging.
   - Upload all files of `{gen_id}` to `indexes/tenant_{tenant_id}_{model_slug}/{gen_id}/` first.
   - Atomically publish `indexes/tenant_{tenant_id}_{model_slug}/active_generation.json` via `put_bytes`.
   - Also update local cache pointer so the publishing process stays warm, and prune old generations beyond `keep=3` both locally and in S3.
2. **Read (`get_active_generation_path`):**
   - Fetch `indexes/tenant_{tenant_id}_{model_slug}/active_generation.json` from S3.
   - Check if `{cache_dir}/tenant_{tenant_id}_{model_slug}/{gen_id}/index.faiss` (and `bm25.pkl` when expected) exists locally.
   - On cache miss, download `indexes/tenant_{tenant_id}_{model_slug}/{gen_id}/` into a temp staging directory and atomically rename into `{cache_dir}/tenant_{tenant_id}_{model_slug}/{gen_id}` so concurrent readers never observe partial files.
3. **Ingestion Task (`backend/ingestion/task_queue.py`, `backend/routers/documents.py`):**
   - `upload_document` and `retry_document_ingestion` store the original via `storage_service.store_file(...)`, persist `doc.storage_key` and `doc.content_sha256`, and pass `doc.storage_key` (or `file_path` for backward compatibility) to `process_document_task`.
   - Worker `process_document` materializes the source file locally via `storage_service.materialize_file(...)` before extraction, runs `build_and_publish_generation`, and cleans up temporary extracted artifacts while preserving the durable original in object storage.
   - `reconcile_indexes.py` reads/repairs against the active `storage_service` + `IndexGenerationManager` so drift checks work identically in `s3` mode.

---

### 4.3 Health & Readiness Probes (`backend/main.py`)

Add two unauthenticated health endpoints outside tenant/auth dependencies:

1. **`GET /health/live`**
   - Always returns HTTP `200` `{"status": "alive"}` with zero DB/Redis/disk/model I/O.

2. **`GET /health/ready`**
   - Returns HTTP `200` when all required checks pass, or HTTP `503` when any required check is not ready.
   - Response shape:
     ```json
     {
       "status": "ready",
       "checks": {
         "database": {"ok": true, "detail": "connected"},
         "migrations": {"ok": true, "detail": "022_structured_conversation_context"},
         "redis": {"ok": true, "detail": "pong"},
         "storage": {"ok": true, "detail": "s3:dataspeak-storage"},
         "embeddings": {"ok": true, "detail": "ready"}
       }
     }
     ```
   - **Check behaviors:**
     - `database`: `SELECT 1` with short timeout.
     - `migrations`: verifies `alembic_version` equals the expected Alembic head (or `schema_preflight.inspect_database_layout` is `LAYOUT_CURRENT`). Once verified, cache the verified head in memory so `/health/ready` does not re-scan `information_schema` on every probe; clear/re-check if `alembic_version` changes or DB check fails.
     - `redis`: `PING` when `REDIS_URL` or `CELERY_BROKER_URL` is configured; reports `{"ok": true, "detail": "not_configured"}` in SQLite-only local dev.
     - `storage`: `storage_service.health_check()`.
     - `embeddings`: controlled by `WARMUP_EMBEDDINGS_ON_STARTUP` (default `true` when `ENVIRONMENT=production` or explicitly set to `true` in Docker; `false` in unit tests / lightweight local dev). When enabled, a background daemon thread started in FastAPI lifespan loads the default `SentenceTransformer` (`all-MiniLM-L6-v2`). While loading, `/health/ready` returns `503` with `embeddings: {"ok": false, "detail": "warming"}`; if loading fails, returns `503` with error summary; once loaded, returns `200`.

---

### 4.4 Containerization (`Dockerfile`, `.dockerignore`, `docker-compose.yml`)

- **`Dockerfile`:**
  - Multi-stage build on `python:3.11-slim`.
  - Builder stage installs `build-essential`, `libpq-dev`, and compiles/installs pinned `backend/requirements.txt` into a venv/prefix.
  - Runtime stage installs only runtime libs (`libpq5`, `curl`), copies installed Python packages + `backend/` source, creates non-root user `appuser`, sets `PYTHONPATH=/app/backend` and `PYTHONUNBUFFERED=1`.
  - Single shared image used by both `api` and `worker` services.
- **`.dockerignore`:**
  - Excludes `.git`, `node_modules`, `dist`, `vector_store`, `storage`, `*.db`, `.venv`, `.trail/cache`, `graft`, `.env`, `docs`, `tests` (or keeps `backend/scripts` while excluding heavy frontend/dev artifacts).
- **`docker-compose.yml`:**
  - `postgres`: `postgres:16-alpine`, persistent volume `pg_data`, healthcheck `pg_isready`.
  - `redis`: `redis:7-alpine`, persistent volume `redis_data`, healthcheck `redis-cli ping`.
  - `minio`: `minio/minio`, persistent volume `minio_data`, ports `9000` (API) & `9001` (console), healthcheck.
  - `minio-init`: one-shot `minio/mc` container creating bucket `dataspeak-storage` if absent.
  - `api`: builds `.`, runs `python backend/scripts/migrate.py upgrade && uvicorn backend.main:app --host 0.0.0.0 --port 8000`, `STORAGE_BACKEND=s3`, `WARMUP_EMBEDDINGS_ON_STARTUP=true`, depends on healthy `postgres`, `redis`, `minio-init`, healthcheck polling `http://localhost:8000/health/ready` (`start_period: 45s`, `interval: 10s`, `retries: 6`). **No shared storage or vector_store volume with `worker`.**
  - `worker`: builds `.`, runs `celery -A celery_app worker --loglevel=info --concurrency=2`, `STORAGE_BACKEND=s3`, depends on healthy `postgres`, `redis`, `minio-init`. **No shared storage or vector_store volume with `api`.**
  - Optional named volume `hf_cache` mounted at `/home/appuser/.cache/huggingface` on `api` and `worker` to avoid re-downloading `all-MiniLM-L6-v2` on container recreate (strictly model weights, never user documents or indexes).

---

### 4.5 Verification & Closing `QA-NR2-20261019-EVIDENCE` (`T2-04`)

1. **Automated Offline / CI Tests (no Docker required):**
   - `StorageAdapter` contract tests covering both `LocalStorageAdapter` and `S3StorageAdapter` (using an in-memory stubbed boto3 client) for documents, datasets, and directory upload/download.
   - `IndexGenerationManager` tests for S3 publish + stateless cache hydration + Redis/fallback locking.
   - `/health/live` and `/health/ready` endpoint tests verifying `503` during warming/failing dependencies and `200` once ready.
   - Existing `python -m pytest tests -q` and `python -m pytest backend/tests -q` remain green.
2. **Live Container Recovery & `QA-NR2` Verification (`RUN_LIVE_DOCKER_TESTS=1` / Compose Run):**
   - Boot full stack with `docker compose up -d --build` and wait for `api` `/health/ready` = `200`.
   - Upload a RAG document via API -> verify Celery worker ingests from MinIO and publishes generation to MinIO -> query/chat from API returns grounded citation without shared disks.
   - Upload a CSV dataset via API -> `docker compose restart api` -> dataset preview/analytics still succeeds from MinIO.
   - Trigger document ingestion and issue `docker compose kill -s SIGKILL worker` mid-task, then `docker compose up -d worker` -> verify recovery without data loss, `reconcile_indexes.py` reports 0 drift, and search succeeds.
   - **Celery `SIGKILL` Recovery Configuration (Builder-Check Resolution):** `backend/celery_app.py` sets `task_reject_on_worker_lost=True` (for child worker crashes) and reads `CELERY_VISIBILITY_TIMEOUT` (default `1200` seconds, safely above `task_time_limit=900` to prevent duplicate execution of long PDF/OCR jobs in production). For the `T2-04` container `SIGKILL` test (where killing PID 1 prevents Celery from nacking), the test overrides `CELERY_VISIBILITY_TIMEOUT=15` in the test Compose environment so Redis redelivers within the test window without altering production defaults.
   - Capture command outputs and record `QA-NR2-20261019-EVIDENCE` closure in PR 1 verification notes.

---

## 5. Decisions Made & What's Left to the Builder

### Calls Made (Design Decisions)
1. **CSV/Excel datasets folded into `T2-01`:** `backend/routers/files.py` and `backend/routers/file_insights.py` currently read/write local `UPLOAD_DIR`; migrating them onto `StorageAdapter` now prevents datasets from breaking after `api` restarts in Compose.
2. **Redis distributed lock for `IndexGenerationManager`:** Use `redis.lock.Lock` when `REDIS_URL` / `CELERY_BROKER_URL` is set, with `ProcessTenantLock` fallback for Redis-free local/unit tests.
3. **Cached Alembic head verification in `/health/ready`:** Cache the verified `LAYOUT_CURRENT` / head check after first pass so frequent orchestrator readiness probes do not repeatedly inspect all 46+ tables.
4. **Opt-in startup embedding warm-up (`WARMUP_EMBEDDINGS_ON_STARTUP`):** Enabled in containers/production (`true`) so `/health/ready` respects the ~10s `SentenceTransformer` warm-up window, and `false` by default in lightweight unit tests.
5. **Celery `SIGKILL` recovery (`CELERY_VISIBILITY_TIMEOUT` + `task_reject_on_worker_lost=True`):** Default `CELERY_VISIBILITY_TIMEOUT=1200` (above `task_time_limit=900` so long PDF/OCR jobs are never double-executed), with `task_reject_on_worker_lost=True` for child crashes and a `CELERY_VISIBILITY_TIMEOUT=15` override in the `T2-04` Compose `SIGKILL` test so redelivery completes inside a normal test run.

### Left to the Builder
- Exact boto3 client retry/timeout configuration and local cache eviction/cleanup details in `S3StorageAdapter`.
- Exact Dockerfile multi-stage layer ordering and `docker-compose.yml` environment variable defaults (e.g., local dev Postgres/MinIO credentials).
- Whether `tests/` uses a lightweight in-process boto3 stub or `moto` (avoiding heavy new test dependencies if a clean stub suffices).
