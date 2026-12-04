# QA-NR2-20261019-EVIDENCE — Durable Container Stack & Recovery Verification

**Date:** 2026-12-04  
**Baseline:** `6994440` (PR #39 merged on `main`)  
**Branch:** `trail_main_sync`  
**Docker / Compose:** Docker Engine `29.7.2`, Docker Compose `v5.3.1`  
**Tasks Closed:** `T2-01`–`T2-04` (`NR-3.1-A`), `QA-NR2-20261019-EVIDENCE` (durable storage, multi-process API + Celery worker recovery, restart persistence)

---

## 1. Scope & Verified Properties

This report closes the **Track 2 — PR 1 (Task 6)** live Docker Compose verification gate and **`QA-NR2-20261019-EVIDENCE`** durable-storage / worker-recovery requirements:

- **Stateless Container Topology (`T2-02`):** `api` and `worker` run as separate containers with **zero shared `storage/` or `vector_store/` volumes** (`hf_cache` only), backed by PostgreSQL 16, Redis 7, and MinIO S3-compatible object storage (`minio-init` creates `dataspeak-storage`).
- **Health Probes & Non-Blocking Warm-Up (`T2-03`):** `GET /health/live` returns `200 {"status": "alive"}` immediately; `GET /health/ready` gates on `database`, `migrations` (`LAYOUT_CURRENT`), `redis`, `storage` (`s3:dataspeak-storage`), and `embeddings` warm-up before returning `200 {"status": "ready"}`.
- **Cross-Container RAG & Dataset Durability (`T2-01`, `T2-04`):**
  - Uploading a RAG document to `api` dispatches ingestion to `worker`, which persists the original and FAISS/BM25 index generation to MinIO; `api` hydrates from MinIO and returns a grounded `[Source: ...]` citation without shared disks.
  - Uploading a CSV dataset to `api`, restarting the `api` container (`docker compose restart api`), and polling `/health/ready` preserves dataset row reads (`GET /api/files/{id}/data`) from MinIO.
- **Worker SIGKILL Recovery & Zero-Drift Reconciliation (`T2-04`):**
  - Killing `worker` mid-task with `SIGKILL` (`docker compose kill -s SIGKILL worker`) and bringing `worker` back up (`CELERY_VISIBILITY_TIMEOUT=15`, `task_acks_late=True`, `task_reject_on_worker_lost=True`) redelivers and completes the interrupted document ingestion.
  - Running `python backend/scripts/reconcile_indexes.py --dry-run` inside `api` reports `Stalled Processing Jobs: 0`, `Orphan Upload Files: 0`, `Stale Staging Directories: 0`, and zero `[DRIFT]` / `[STALLED JOB]` entries.

### Scope Boundaries (Tracked in Track 2 — PR 2)
- Backup/restore rehearsal and operator runbook remain tracked under **`T2-06`**.
- $0 cloud deployment manifests/configs remain tracked under **`T2-05`**.
- Final Release Candidate sign-off (`NR1` + `NR2` + `NR3`) remains tracked under **`T2-07`**.

---

## 2. Live Compose Findings & Fixes Applied

Live PostgreSQL + Docker Compose execution uncovered two real compatibility issues and two test-harness issues that were fixed and verified:

1. **SQLAlchemy 2.1 PostgreSQL Driver Default (`backend/database.py`, `backend/migrations/env.py`, `backend/scripts/migrate.py`, `backend/scripts/schema_preflight.py`):**
   - `backend/requirements.txt` pins `sqlalchemy==2.1.9` and `psycopg2-binary==2.9.13`. SQLAlchemy 2.1 defaults bare `postgresql://` URLs to `psycopg` (v3), causing `ModuleNotFoundError: No module named 'psycopg'` on `api` startup.
   - Added `normalize_database_url()` in `backend/database.py` (normalizing `postgres://` and `postgresql://` to `postgresql+psycopg2://` while leaving explicit driver URLs and `sqlite:///...` untouched) and wired it into `env.py`, `migrate.py`, and `schema_preflight.py` (covered by `test_normalize_database_url_for_sqlalchemy_21` in `tests/test_health_probes.py`).
2. **PostgreSQL `alembic_version.version_num` Width (`backend/migrations/env.py`):**
   - Alembic's default `alembic_version.version_num` is `VARCHAR(32)`. PostgreSQL enforces this limit (unlike SQLite) and failed at `006_hash_api_keys_and_encrypt_db_credentials` (44 chars) with `StringDataRightTruncation`.
   - Widened `alembic_version.version_num` to `VARCHAR(128)` on PostgreSQL before `context.configure(...)` in `backend/migrations/env.py`.
3. **Live Test Harness Fixes (`tests/test_track2_live_docker.py`):**
   - Updated `test_3` dataset upload path from `/api/files/upload` to `/api/files/upload-dataset`.
   - Added `_compose_env()` to strip `tests/conftest.py` test-isolation env vars (`SECRET_KEY`, `ENVIRONMENT`, `DATABASE_URL`, etc.) from `docker compose` subprocesses and used `--no-deps` when restarting `worker` in `test_4` so `api` is not recreated with a mismatched `SECRET_KEY` mid-test.

---

## 3. Executed Commands & Observed Outputs

### Live Docker Compose Stack & Recovery Suite
```powershell
$env:CELERY_VISIBILITY_TIMEOUT="15"; docker compose up -d
docker compose ps
```
Observed `docker compose ps`:
```text
NAME                         IMAGE                             SERVICE    STATUS                    PORTS
trail_main_sync-api-1        trail_main_sync-api               api        Up 11 seconds (healthy)   0.0.0.0:8000->8000/tcp
trail_main_sync-minio-1      cgr.dev/chainguard/minio:latest   minio      Up 3 minutes              0.0.0.0:9000-9001->9000-9001/tcp
trail_main_sync-postgres-1   postgres:16-alpine                postgres   Up 3 minutes (healthy)    5432/tcp
trail_main_sync-redis-1      redis:7-alpine                    redis      Up 3 minutes (healthy)    6379/tcp
trail_main_sync-worker-1     trail_main_sync-worker            worker     Up Less than a second     8000/tcp
```

```powershell
$env:RUN_LIVE_DOCKER_TESTS="1"; python -m pytest tests/test_track2_live_docker.py -v
```
Observed output:
```text
tests/test_track2_live_docker.py::test_1_health_live_and_ready PASSED    [ 25%]
tests/test_track2_live_docker.py::test_2_rag_upload_worker_ingest_and_api_search_via_minio PASSED [ 50%]
tests/test_track2_live_docker.py::test_3_dataset_survives_api_restart_via_minio PASSED [ 75%]
tests/test_track2_live_docker.py::test_4_sigkill_worker_recovery_and_reconcile_zero_drift PASSED [100%]

4 passed, 2 warnings in 129.67s (0:02:09)
```

Teardown:
```powershell
docker compose down -v
# Command exited with code 0
```

### Offline Regression & Trail Checks
- `python -m pytest tests/test_health_probes.py -v`: `8 passed`
- `python -m pytest tests/test_nr0_migrations.py -q`: `19 passed`
- `python -m pytest tests -q --ignore=tests/manual`: `940 passed, 9 skipped` (+ `1` transient `multiprocessing.Process.close()` race in `tests/test_automl_service.py::test_feature_importance_aligned_with_categorical_onehot`, which passed on immediate rerun: `python -m pytest tests/test_automl_service.py -v` → `18 passed`)
- `python -m pytest backend/tests -q`: `8 passed`
- `trail.cmd build` + `trail.cmd build --check`: `graph check: OK` (`4077 nodes, 10403 edges, 373 cards`)
- `trail.cmd check`: `no conflicts`
