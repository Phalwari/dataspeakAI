# Track 2 PR 2 — Strict $0 Cloud Cutover, Rehearsal & RC Sign-Off Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package DataSpeakAI for a strict $0-forever cloud topology (Vercel + Neon + Upstash + Cloudflare R2 + Hugging Face Docker Spaces 16 GB), rehearse backup/restore/upgrade/rollback on the containerized stack (`T2-06`), execute live $0 cloud cutover (`T2-05`), and record final `NR1`/`NR2`/`NR3` Release Candidate sign-off (`T2-07`).

**Architecture:** Fix two cloud-runtime incompatibilities first (`rediss://` TLS in Celery and `boto3>=1.36` CRC32 checksums on R2), then add single-container HF Spaces packaging (`Dockerfile.hf` + `deploy/hf-space/start.sh`) and `docker-compose.prod.yml` alongside operator docs. Execute the local Docker Compose `T2-06` rehearsal before guiding live 5-account provisioning and recording `T2-07` RC sign-off.

**Tech Stack:** Python 3.11, FastAPI, Celery 5.7, Redis 8.2 (`rediss://`), `boto3==1.37.38`, Docker / Docker Compose, PostgreSQL 16 (Neon), Upstash Redis, Cloudflare R2, Hugging Face Docker Spaces, Vercel, pytest.

**Spec:** [2026-12-04-track-2-pr2-zero-cost-cloud-cutover-design.md](../specs/2026-12-04-track-2-pr2-zero-cost-cloud-cutover-design.md)

## Global Constraints

- `STORAGE_BACKEND=local` must remain the default for local non-Docker development and all existing offline test suites (`tests/`, `backend/tests/`) must continue to pass.
- Never commit live cloud secrets, API keys, or `.env` files into git.
- `docker-compose.prod.yml` must never mount shared `storage/` or `vector_store/` volumes between `api` and `worker` (only `hf_cache`).
- `deploy/hf-space/start.sh` must use LF (`\n`) line endings (never `\r\n`), run as UID `1000`, expose port `7860`, and propagate child process exits non-zero.
- Production `ENVIRONMENT=production` requires non-default `SECRET_KEY`, `WIDGET_HMAC_SECRET`, and explicit non-wildcard `CORS_ORIGINS`.

## Review Focus

1. **`rediss://` without `ssl_cert_reqs` crashes Celery on Upstash:** Pinned by `test_celery_rediss_auto_configures_tls_and_override` in Task 1.
2. **`boto3==1.37.38` default CRC32 checksums break Cloudflare R2 `PutObject`:** Pinned by `test_s3_adapter_configures_r2_compatible_checksum_policy` in Task 1.
3. **Windows `\r\n` (CRLF) in `deploy/hf-space/start.sh` causes `exec /app/deploy/hf-space/start.sh: no such file or directory` in Linux containers:** Pinned by `test_hf_space_packaging_and_lf_line_endings` in Task 2.
4. **`docker-compose.prod.yml` accidentally mounting shared `storage/` or `vector_store/` volumes or omitting `STORAGE_BACKEND=s3`:** Pinned by `test_docker_compose_prod_stateless_contract` in Task 2.
5. **`.env.example` missing Track 2 variables (`STORAGE_BACKEND`, `S3_*`, `CELERY_*`, `CORS_ORIGINS`, `WARMUP_EMBEDDINGS_ON_STARTUP`):** Pinned by `test_env_example_and_render_yaml_document_track2_vars` in Task 3.

---

### Task 1: Upstash `rediss://` TLS in Celery & Cloudflare R2 Checksum Compatibility in `S3StorageAdapter`

**Files:**
- Modify: `backend/celery_app.py:1-27`
- Modify: `backend/services/storage.py:310-345`
- Test: `tests/test_celery_recovery_config.py`
- Test: `tests/test_storage_adapter.py`

**Interfaces:**
- Consumes: `os.getenv("CELERY_BROKER_URL")`, `os.getenv("CELERY_RESULT_BACKEND")`, `os.getenv("CELERY_REDIS_SSL_CERT_REQS")`
- Produces: `_build_redis_ssl_options(url: str) -> dict | None` in `backend/celery_app.py`; `S3StorageAdapter.__init__` configuring `botocore.config.Config(s3=..., request_checksum_calculation="when_required", response_checksum_validation="when_required")` in `backend/services/storage.py`.

- [ ] **Step 1: Write failing tests for `rediss://` TLS and R2 checksum `Config`**

Add to `tests/test_celery_recovery_config.py`:
```python
def test_celery_rediss_auto_configures_tls_and_override(monkeypatch):
    import ssl
    try:
        monkeypatch.setenv("CELERY_BROKER_URL", "rediss://default:tok@upstash.io:6379/0")
        monkeypatch.setenv("CELERY_RESULT_BACKEND", "rediss://default:tok@upstash.io:6379/0")
        monkeypatch.delenv("CELERY_REDIS_SSL_CERT_REQS", raising=False)
        reloaded = importlib.reload(celery_app_module)
        assert reloaded.celery_app.conf.broker_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}
        assert reloaded.celery_app.conf.redis_backend_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}

        monkeypatch.setenv("CELERY_REDIS_SSL_CERT_REQS", "CERT_NONE")
        reloaded = importlib.reload(celery_app_module)
        assert reloaded.celery_app.conf.broker_use_ssl == {"ssl_cert_reqs": ssl.CERT_NONE}
    finally:
        monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
        monkeypatch.delenv("CELERY_RESULT_BACKEND", raising=False)
        monkeypatch.delenv("CELERY_REDIS_SSL_CERT_REQS", raising=False)
        importlib.reload(celery_app_module)
```

Add to `tests/test_storage_adapter.py`:
```python
def test_s3_adapter_configures_r2_compatible_checksum_policy(monkeypatch, tmp_path):
    captured = {}

    def fake_client(service_name, **kwargs):
        captured["service_name"] = service_name
        captured["kwargs"] = kwargs
        return _InMemoryS3Client()

    monkeypatch.setattr("boto3.client", fake_client)
    S3StorageAdapter(
        endpoint_url="https://example.r2.cloudflarestorage.com",
        bucket="dataspeak-storage",
        access_key_id="ak",
        secret_access_key="sk",
        region_name="auto",
        force_path_style=True,
        cache_dir=str(tmp_path / "cache"),
    )
    cfg = captured["kwargs"]["config"]
    assert cfg.s3 == {"addressing_style": "path"}
    assert cfg.request_checksum_calculation == "when_required"
    assert cfg.response_checksum_validation == "when_required"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_celery_recovery_config.py tests/test_storage_adapter.py -v`
Expected: FAIL on the two new tests (`broker_use_ssl` is `None` / unset, and `request_checksum_calculation` is not `"when_required"`).

- [ ] **Step 3: Implement `_build_redis_ssl_options(url: str) -> dict | None` in `backend/celery_app.py`**

Read `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` into locals; if a URL starts with `rediss://`, resolve `CELERY_REDIS_SSL_CERT_REQS` (default `CERT_REQUIRED`, supporting `CERT_REQUIRED`, `CERT_OPTIONAL`, `CERT_NONE` via `ssl.<NAME>`) and pass `broker_use_ssl` / `redis_backend_use_ssl` into `celery_app.conf.update(...)` only when non-`None`.

- [ ] **Step 4: Update `S3StorageAdapter.__init__` in `backend/services/storage.py`**

Build `botocore.config.Config` with `s3={"addressing_style": "path" if force_path_style else "virtual"}`, `request_checksum_calculation="when_required"`, and `response_checksum_validation="when_required"`, falling back to `Config(s3=...)` on `TypeError` for older botocore/stubs.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_celery_recovery_config.py tests/test_storage_adapter.py -v`
Expected: All tests PASS.

- [ ] **Step 6: Commit**

```powershell
git add backend/celery_app.py backend/services/storage.py tests/test_celery_recovery_config.py tests/test_storage_adapter.py
git commit -m "fix(cloud): support Upstash rediss TLS in Celery and R2 checksums in S3StorageAdapter"
```

---

### Task 2: Hugging Face Docker Spaces Packaging & Production Compose

**Files:**
- Create: `Dockerfile.hf`
- Create: `deploy/hf-space/start.sh`
- Create: `docker-compose.prod.yml`
- Modify: `.gitattributes` (create if missing) to enforce `deploy/hf-space/start.sh text eol=lf`
- Test: `tests/test_cloud_deployment_configs.py`

**Interfaces:**
- Consumes: `backend/requirements.txt`, `backend/scripts/migrate.py`, `backend/main.py`, `backend/celery_app.py`
- Produces: Single-container HF Spaces image (`EXPOSE 7860`, UID `1000`, `CMD ["/app/deploy/hf-space/start.sh"]`) and stateless external-service `docker-compose.prod.yml`.

- [ ] **Step 1: Write failing static contract tests in `tests/test_cloud_deployment_configs.py`**

Create `tests/test_cloud_deployment_configs.py` with:
- `test_hf_space_packaging_and_lf_line_endings()`: asserts `Dockerfile.hf` exists, uses `python:3.11-slim`, creates UID `1000`, exposes `7860`, invokes `/app/deploy/hf-space/start.sh`; asserts `deploy/hf-space/start.sh` exists, contains **no** `\r\n` bytes, runs `migrate.py upgrade`, starts `celery` and `uvicorn`, and binds `${PORT:-7860}`.
- `test_docker_compose_prod_stateless_contract()`: parses `docker-compose.prod.yml` with `yaml.safe_load`, asserts `api` and `worker` exist, no local `postgres`/`redis`/`minio` containers, both set `STORAGE_BACKEND=s3`, both mount only `hf_cache:/home/appuser/.cache/huggingface` (no `storage` or `vector_store` volumes), and `api` healthcheck polls `/health/ready`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloud_deployment_configs.py -v`
Expected: FAIL with missing `Dockerfile.hf`, `deploy/hf-space/start.sh`, `docker-compose.prod.yml`.

- [ ] **Step 3: Create `Dockerfile.hf`, `deploy/hf-space/start.sh`, `.gitattributes`, and `docker-compose.prod.yml`**

- `Dockerfile.hf`: multi-stage CPU-PyTorch build identical to `Dockerfile`, with `useradd --create-home --uid 1000 --shell /bin/bash appuser`, `COPY --chown=appuser:appuser deploy/hf-space/start.sh /app/deploy/hf-space/start.sh`, `RUN sed -i 's/\r$//' /app/deploy/hf-space/start.sh && chmod 0755 /app/deploy/hf-space/start.sh`, `EXPOSE 7860`, `CMD ["/app/deploy/hf-space/start.sh"]`.
- `deploy/hf-space/start.sh` (LF line endings): runs `python backend/scripts/migrate.py upgrade`, starts Celery worker (`celery -A celery_app worker --loglevel=info --concurrency="${CELERY_CONCURRENCY:-2}"`) and Uvicorn (`uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-7860}"`), traps `SIGTERM`/`SIGINT` to terminate both, and exits non-zero if either PID exits.
- `docker-compose.prod.yml`: stateless `api` and `worker` services wired via `${VAR}` env vars to external Neon, Upstash, and R2/S3, with `hf_cache` volume only.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cloud_deployment_configs.py tests/test_celery_recovery_config.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add Dockerfile.hf deploy/hf-space/start.sh docker-compose.prod.yml .gitattributes tests/test_cloud_deployment_configs.py
git commit -m "feat(deploy): add HF Docker Spaces single-container packaging and docker-compose.prod.yml"
```

---

### Task 3: Operator Configs & Zero-Cost Cloud Deployment Guide (`T2-05` Docs & Manifests)

**Files:**
- Modify: `.env.example`
- Modify: `render.yaml`
- Create: `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`
- Test: `tests/test_cloud_deployment_configs.py`

**Interfaces:**
- Consumes: `Dockerfile.hf`, `docker-compose.prod.yml`, `vercel.json`, `backend/services/storage.py`, `backend/main.py`
- Produces: Complete `.env.example`, annotated `render.yaml`, and turnkey `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`.

- [ ] **Step 1: Add env-completeness test to `tests/test_cloud_deployment_configs.py`**

Add `test_env_example_and_render_yaml_document_track2_vars()`: asserts `.env.example` defines `STORAGE_BACKEND`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`, `S3_FORCE_PATH_STYLE`, `STORAGE_CACHE_DIR`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_VISIBILITY_TIMEOUT`, `CORS_ORIGINS`, `WARMUP_EMBEDDINGS_ON_STARTUP`, `GEMINI_API_KEY`; asserts `render.yaml` references `CLOUD_DEPLOYMENT_ZERO_COST.md` and notes the 512 MB free-tier OOM / >=2 GB RAM requirement.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloud_deployment_configs.py::test_env_example_and_render_yaml_document_track2_vars -v`
Expected: FAIL on missing keys in `.env.example` and missing annotation in `render.yaml`.

- [ ] **Step 3: Update `.env.example`, `render.yaml`, and create `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`**

- `.env.example`: keep local dev defaults (`ENVIRONMENT=development`, `DATABASE_URL=sqlite:///./app.db`, `STORAGE_BACKEND=local`) and document all Track 2 `S3_*`, `CELERY_*`, `CORS_ORIGINS`, `WARMUP_EMBEDDINGS_ON_STARTUP`, and `GEMINI_API_KEY` variables.
- `render.yaml`: add header comments documenting that Render's 512 MB free tier OOMs on PyTorch/FAISS (`>= 2 GB` RAM tier required) and linking `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`.
- `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`: step-by-step guide in provisioning order (**1. Neon PostgreSQL → 2. Upstash Redis → 3. Cloudflare R2 [with AWS S3 drop-in fallback] → 4. Hugging Face Docker Space (`Dockerfile.hf`) → 5. Vercel (`VITE_API_BASE_URL` + `CORS_ORIGINS`)**), secret generation, and live smoke checks.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cloud_deployment_configs.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add .env.example render.yaml docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md tests/test_cloud_deployment_configs.py
git commit -m "docs(deploy): update .env.example, annotate render.yaml, and add $0 cloud deployment guide"
```

---

### Task 4: `T2-06` Live Backup, Restore, Upgrade & Rollback Rehearsal

**Files:**
- Modify: `docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md`
- Create: `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md`

**Interfaces:**
- Consumes: `docker-compose.yml`, `backend/scripts/migrate.py`, `backend/scripts/reconcile_indexes.py`, `backend/scripts/schema_preflight.py`
- Produces: Timed, verified backup/restore/downgrade/upgrade/reconcile evidence and updated operator runbook.

- [ ] **Step 1: Boot local Docker Compose stack and seed rehearsal data**

Run `docker compose up -d --build`, wait for `/health/ready` == `200`, and verify Postgres + MinIO contain schema tables and at least one uploaded object/record.

- [ ] **Step 2: Execute and time Postgres backup & restore (`pg_dump` / `pg_restore`)**

Time `docker compose exec -T postgres pg_dump -U dataspeak -Fc dataspeak` to a temporary dump file, verify restore into a rehearsal database (`createdb` + `pg_restore`), and confirm row/table integrity + `schema_preflight.py`.

- [ ] **Step 3: Execute and time MinIO object storage backup & restore + `reconcile_indexes.py`**

Verify MinIO bucket mirror/backup & restore round-trip and run `docker compose exec -T api python backend/scripts/reconcile_indexes.py --dry-run` confirming `0` stalled jobs, `0` orphan files, and `0` drift.

- [ ] **Step 4: Execute and time Alembic single-revision downgrade & upgrade**

Run `alembic -c backend/alembic.ini downgrade -1`, verify `alembic current`, then run `alembic -c backend/alembic.ini upgrade head` and `python backend/scripts/schema_preflight.py` (`LAYOUT_CURRENT`), then tear down cleanly (`docker compose down -v`).

- [ ] **Step 5: Document rehearsal timings and commands**

Write `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md` with exact commands, measured durations, and outputs, and add a timed rehearsal summary section to `docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md`.

- [ ] **Step 6: Commit**

```powershell
git add docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md docs/setup/UPGRADE_AND_ROLLBACK_GUIDE.md
git commit -m "docs(ops): record T2-06 backup, restore, upgrade, and rollback rehearsal"
```

---

### Task 5: `T2-05` Guided Live $0 Cloud Cutover & Smoke Verification (Human-in-the-Loop Checkpoint)

**Files:**
- Modify (only if live deployment reveals a config fix): deployment config files as needed
- Record outputs for Task 6 (`T2-07` RC sign-off).

- [ ] **Step 1: Push branch to GitHub**

Push `refresh_trail_branch` to `origin` so Vercel and HF Spaces can build from the branch/repo.

- [ ] **Step 2: Guide user through 5-account provisioning in dependency order**

Walk the user step-by-step using `docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md`:
1. **Neon** PostgreSQL database URL (`postgresql://...sslmode=require`).
2. **Upstash** Redis URL (`rediss://...`, `/0`).
3. **Cloudflare R2** bucket + S3 API credentials (`S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION=auto`, `S3_FORCE_PATH_STYLE=true`) — or **AWS S3** trial bucket fallback (`S3_ENDPOINT_URL` unset, `S3_FORCE_PATH_STYLE=false`).
4. **Hugging Face Docker Space** (16 GB RAM, 2 vCPU, port `7860`, `Dockerfile.hf` via Space `Dockerfile`).
5. **Vercel** SPA (`VITE_API_BASE_URL=<HF Space URL>`), then update HF Space `CORS_ORIGINS` / `FRONTEND_URL` to the Vercel URL.

- [ ] **Step 3: Verify live deployment end-to-end**

Confirm:
- `GET <HF Space URL>/health/live` → `200 {"status": "alive"}`
- `GET <HF Space URL>/health/ready` → `200 {"status": "ready"}` (all 5 checks `ok: true`)
- Vercel frontend loads, signs in, uploads a document, receives a grounded `[Source: ...]` citation, and retains data after a Space restart.

---

### Task 6: `T2-07` Final Release Candidate Sign-Off (`NR1` + `NR2` + `NR3`)

**Files:**
- Create: `docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md`
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Publish `docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md`**

Link all gate evidence:
- `docs/reports/2026-12-03-release-evidence-matrix-i01-i18.md`
- `docs/reports/2026-12-03-qa-nr2-durable-stack-evidence.md`
- `docs/reports/2026-12-04-t2-06-backup-restore-rehearsal.md`
- Live $0 cutover verification results from Task 5
- Full offline regression results (`pytest tests -q --ignore=tests/manual`, `pytest backend/tests -q`, `npm test`, `npx tsc --noEmit`, `npm run build`, `npm run build:widget`).

- [ ] **Step 2: Archive `T2-05`–`T2-07` in `todo.md` and update `CHANGELOG.md`**

Move `T2-05`–`T2-07` and the Phase NR-2 RC sign-off checkbox to completed/archived in `todo.md`, update the Selected phase work area status to Completed, and record Track 2 PR 2 entries under `## [Unreleased]` in `CHANGELOG.md`.

- [ ] **Step 3: Run full verification & Trail checks**

```powershell
python -m pytest tests -q --ignore=tests/manual
python -m pytest backend/tests -q
cmd.exe /c "npm test"
cmd.exe /c "npx tsc --noEmit"
cmd.exe /c "npm run build"
cmd.exe /c "npm run build:widget"
trail.cmd build --check
trail.cmd check
```

- [ ] **Step 4: Commit**

```powershell
git add docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md todo.md CHANGELOG.md
git commit -m "docs(release): complete Track 2 PR 2 RC sign-off (T2-05-T2-07)"
```
