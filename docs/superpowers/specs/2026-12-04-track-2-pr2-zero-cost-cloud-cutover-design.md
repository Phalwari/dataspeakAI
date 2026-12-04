# DataSpeakAI — Track 2 PR 2 Design: Strict $0 Cloud Cutover, Backup/Restore Rehearsal & RC Sign-Off

**Date:** 2026-12-04  
**Scope:** Track 2 — PR 2 (`T2-05`, `T2-06`, `T2-07`)  
**Parent Plan:** [2026-12-03-next-phases-track-1-3-2-plan.md](../../plans/2026-12-03-next-phases-track-1-3-2-plan.md)  
**Pathway Mapping:** `NR-3.1-A` (`T07`, `T08`) & `NR-3.2-B` (`T05`, `T06`)  
**Delivery Strategy:** Approach B — Strict $0 Forever (Vercel + Neon + Upstash + Cloudflare R2 + Hugging Face Docker Spaces 16 GB), with AWS S3 documented as a 1-env-var drop-in fallback for object storage.

---

## 1. Intent & Why

Track 2 PR 1 (`T2-01`–`T2-04`, merged via PR #39/#40) proved stateless S3/MinIO object storage, multi-container Docker Compose orchestration, `/health/live` + `/health/ready` probes, and mid-flight Celery `SIGKILL` recovery locally, closing `QA-NR2-20261019-EVIDENCE`.

Three release-readiness items remain to complete Track 2 and sign off on `NR1`, `NR2`, and `NR3`:
1. **`T2-05` — $0 Cloud Packaging, Configs & Live Cutover:** Existing `render.yaml` still targets Render's 512 MB free tier (which OOMs on CPU PyTorch + `all-MiniLM-L6-v2` + `faiss-cpu` + `scikit-learn`/`xgboost`), `.env.example` lacks Track 2 `STORAGE_BACKEND`/`S3_*`/`CELERY_*`/`CORS_ORIGINS` variables, and there is no Hugging Face Docker Spaces single-container (`7860`) packaging or external-service `docker-compose.prod.yml`. In addition, two cloud-runtime compatibility gaps must be closed before live cutover: Upstash `rediss://` TLS for Celery and Cloudflare R2 checksum handling in `boto3==1.37.38`.
2. **`T2-06` — Backup, Restore, Upgrade & Rollback Rehearsal:** `docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md` defines upgrade/rollback procedures, but has no live rehearsal timings for `pg_dump`/`pg_restore`, S3/MinIO bucket backup/restore, `alembic downgrade -1` → `upgrade head`, and `reconcile_indexes.py --dry-run` on the containerized stack.
3. **`T2-07` — Final Release Candidate Sign-Off:** Consolidate passing evidence across `NR1`, `NR2`, and `NR3` release gates (including `T2-05` live $0 smoke checks and `T2-06` rehearsal) in `docs/reports/`, archive `T2-05`–`T2-07` in `todo.md`, and update `CHANGELOG.md`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **`T2-05` — Strict $0 Forever Cloud Packaging & Live Cutover:**
  1. Auto-configure TLS (`ssl_cert_reqs`) in `backend/celery_app.py` when `CELERY_BROKER_URL` or `CELERY_RESULT_BACKEND` uses `rediss://` (required by Upstash Redis).
  2. Configure `request_checksum_calculation="when_required"` and `response_checksum_validation="when_required"` in `S3StorageAdapter` (`backend/services/storage.py`) so `boto3==1.37.38` `PutObject`/`GetObject` calls succeed against Cloudflare R2 as well as MinIO and AWS S3.
  3. Add Hugging Face Docker Spaces single-container packaging (`Dockerfile.hf`, `deploy/hf-space/start.sh`) exposing port `7860` as UID `1000`, running `migrate.py upgrade`, Celery worker, and Uvicorn together with clean signal forwarding and crash propagation.
  4. Add `docker-compose.prod.yml` for stateless `api` + `worker` wired to external Neon/Upstash/R2, update `.env.example`, annotate `render.yaml` (`>= 2 GB` RAM required), and publish `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`.
  5. Complete live $0 provisioning in dependency order (**Neon → Upstash → Cloudflare R2 [or AWS S3 fallback] → HF Docker Space → Vercel**) and verify `/health/live`, `/health/ready` (`200`), RAG upload + grounded citation, and Space restart persistence.
- **`T2-06` — Backup, Restore, Upgrade & Rollback Rehearsal:**
  - Execute and time `pg_dump`/`pg_restore`, MinIO/S3 object backup/restore, `alembic downgrade -1` → `upgrade head`, and `reconcile_indexes.py --dry-run` against the containerized stack.
  - Record measured timings and verified commands in `docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md` and `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md`.
- **`T2-07` — Final Release Candidate Sign-Off:**
  - Publish `docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md`, archive `T2-05`–`T2-07` in `todo.md`, and update `CHANGELOG.md`.

### Non-Goals
- Refactoring the embedding pipeline away from local `SentenceTransformer` (`all-MiniLM-L6-v2`) to an external embedding API.
- Provisioning paid AWS EC2/Lightsail compute or paid Render/Railway instances (AWS S3 is documented solely as a 1-env-var drop-in fallback for R2 if needed).
- Adding new product features beyond operational deployment, rehearsal, and release sign-off.

### Anti-Goals
- Never break `STORAGE_BACKEND=local` or existing offline tests (`tests/` and `backend/tests/`).
- Never commit live cloud secrets, API keys, or `.env` files into git.
- Never allow `deploy/hf-space/start.sh` to silently swallow a crashed Celery worker or Uvicorn process, or ship with CRLF (`\r\n`) line endings.
- Never allow `docker-compose.prod.yml` to mount shared `storage/` or `vector_store/` volumes between `api` and `worker`.

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **A — AWS EC2/Lightsail + AWS S3 + Vercel** | Separate `api` & `worker` containers on a 2–4 GB AWS VM with Caddy HTTPS and AWS S3. | Always-on with no 48h sleep, but incurs recurring cost once AWS trial credits/3-month Lightsail expire. | Rejected |
| **B — Strict $0 Forever (Vercel + Neon + Upstash + R2 + HF Spaces 16 GB)** | Free-tier Vercel SPA, Neon Postgres, Upstash Redis (`rediss://`), Cloudflare R2 (10 GB free), and single-container HF Docker Space (16 GB RAM, 2 vCPU). | HF Space sleeps after 48h idle and co-locates `api` + `worker` in one container, but stays $0 forever with 16 GB RAM and zero trial cliff. | **Selected** |
| **C — Hybrid AWS Live Cutover + $0 Manifests** | Deploy live to AWS now while also maintaining HF Spaces/$0 manifests. | Doubles deployment surface and verification work for PR 2. | Rejected |

### Execution Sequencing
1. **Build & verify locally first:** Implement Task 1–3 code/manifests/tests and run the `T2-06` local Docker Compose backup/restore rehearsal (Task 4) with zero external account blockers.
2. **Guided 5-account live cutover (Task 5):** Push the branch, provision **Neon → Upstash → Cloudflare R2 (with AWS S3 fallback) → HF Docker Space → Vercel** in dependency order, and run live smoke verification.
3. **Final RC sign-off & merge (Task 6):** Record `T2-07` sign-off with live evidence, update `todo.md` and `CHANGELOG.md`, run full regression + `trail check`, and merge PR 2 to `main`.

---

## 4. Architecture & Technical Decisions

### 4.1 Upstash Redis `rediss://` TLS Compatibility (`backend/celery_app.py`)
- Upstash Redis enforces TLS (`rediss://...`) and supports only logical DB `/0`.
- `backend/celery_app.py` must inspect `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND`:
  - When a URL starts with `rediss://`, configure `broker_use_ssl` / `redis_backend_use_ssl` with `{"ssl_cert_reqs": <level>}` defaulting to `ssl.CERT_REQUIRED` (overridable via `CELERY_REDIS_SSL_CERT_REQS` supporting `CERT_REQUIRED`, `CERT_OPTIONAL`, `CERT_NONE`).
  - When a URL uses `redis://`, leave SSL options unset so local/Compose Redis continues unchanged.
- Cloud configs and docs must set both `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` to `/0` for Upstash.

### 4.2 Cloudflare R2 + `boto3==1.37.38` Checksum Compatibility (`backend/services/storage.py`)
- `boto3 >= 1.36` enables automatic CRC32 trailing checksums by default, which causes `PutObject` failures against Cloudflare R2's S3-compatible endpoint.
- In `S3StorageAdapter.__init__`, construct `botocore.config.Config` with:
  - `s3={"addressing_style": "path" if force_path_style else "virtual"}`
  - `request_checksum_calculation="when_required"`
  - `response_checksum_validation="when_required"`
- Wrap the checksum kwargs with a `TypeError` fallback to `Config(s3=...)` only if running against an older botocore or test double that does not accept those arguments.

### 4.3 Hugging Face Docker Spaces Packaging (`Dockerfile.hf`, `deploy/hf-space/start.sh`)
- **`Dockerfile.hf`:**
  - Multi-stage `python:3.11-slim` CPU-PyTorch build matching `Dockerfile` (`torch` + `backend/requirements.txt`).
  - Non-root user `appuser` created with explicit UID `1000` (`useradd --create-home --uid 1000 --shell /bin/bash appuser`) to satisfy HF Spaces UID `1000` permission requirements.
  - Copies `backend/` to `/app/backend/` and `deploy/hf-space/start.sh` to `/app/deploy/hf-space/start.sh` (`chmod 0755`, enforced LF line endings via `.gitattributes` or `sed -i 's/\r$//'`).
  - `EXPOSE 7860`, `CMD ["/app/deploy/hf-space/start.sh"]`.
- **`deploy/hf-space/start.sh`:**
  - Runs `python backend/scripts/migrate.py upgrade` before starting services (fails fast if DB/migrations fail).
  - Starts Celery worker (`celery -A celery_app worker --loglevel=info --concurrency="${CELERY_CONCURRENCY:-2}"`) and Uvicorn (`uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-7860}"`) in background subshells, records PIDs, traps `SIGTERM`/`SIGINT` to terminate both, and monitors both PIDs (`wait -n` or polling loop) so if either exits, the other is terminated and the container exits non-zero.

### 4.4 Production Compose & Operator Configuration
- **`docker-compose.prod.yml`:** Runs stateless `api` and `worker` services wired via environment variables to external Neon (`DATABASE_URL`), Upstash (`REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`), and Cloudflare R2 (`STORAGE_BACKEND=s3`, `S3_*`), with only `hf_cache` mounted (never `storage/` or `vector_store/`).
- **`.env.example`:** Documents all required and optional Track 2 variables (`STORAGE_BACKEND`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`, `S3_FORCE_PATH_STYLE`, `STORAGE_CACHE_DIR`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_VISIBILITY_TIMEOUT`, `CORS_ORIGINS`, `WARMUP_EMBEDDINGS_ON_STARTUP`, `GEMINI_API_KEY`) while keeping safe local dev defaults.
- **`render.yaml`:** Retains structure for compatibility while adding clear comments warning that Render's 512 MB free tier OOMs on PyTorch/FAISS (`>= 2 GB` paid tier required) and linking to `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`.
- **`docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`:** Step-by-step operator guide in provisioning order (Neon → Upstash → Cloudflare R2 [with AWS S3 fallback] → HF Docker Space → Vercel), including CORS origin matching, secret generation, and live verification probes.

### 4.5 `T2-06` Rehearsal & `T2-07` RC Sign-Off
- **`T2-06`:** Performed against the local Docker Compose stack (`postgres`, `redis`, `minio`, `api`, `worker`) so every command (`pg_dump`, `pg_restore`, `mc mirror`, `alembic downgrade -1`, `alembic upgrade head`, `reconcile_indexes.py --dry-run`) is executed and timed reproducibly. Results are documented in `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md` and summarized in `docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md`.
- **`T2-07`:** `docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md` links all `NR1`, `NR2`, and `NR3` evidence artifacts, live $0 cutover verification outputs, and full regression results, and updates `todo.md` and `CHANGELOG.md`.

---

## 5. Decisions Made & What's Left to the Builder

### Calls Made (Design Decisions)
1. **Strict $0 Forever (Approach B)** over AWS trial or hybrid manifests, with AWS S3 noted as a 1-env-var drop-in fallback for R2.
2. **Auto-detected `rediss://` TLS in `celery_app.py`** (`ssl.CERT_REQUIRED` default) rather than requiring manual Celery SSL config flags.
3. **`when_required` checksum config in `S3StorageAdapter`** so `boto3==1.37.38` works seamlessly with Cloudflare R2 without pinning an older `boto3`.
4. **Separate `Dockerfile.hf` + `deploy/hf-space/start.sh`** rather than overloading the multi-container `Dockerfile` used by `docker-compose.yml` and `docker-compose.prod.yml`.

### Left to the Builder
- Exact polling/wait loop syntax in `deploy/hf-space/start.sh` (POSIX `sh` or `bash` compatible, guaranteed LF line endings).
- Exact structure and static assertions in `tests/test_cloud_deployment_configs.py`.
- Exact timing capture and formatting in `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md` and `docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md`.
