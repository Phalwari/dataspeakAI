# DataSpeakAI — Release Candidate Sign-Off Report (`NR1` + `NR2` + `NR3` / `T2-07`)

**Date:** 2026-12-04  
**Scope:** Track 2 — PR 2 (`T2-05`, `T2-06`, `T2-07`) / `NR-3.1-A`, `NR-3.2-B`  
**Live Frontend:** https://dataspeak-ai.vercel.app  
**Live Backend (HTTPS via Caddy):** https://13.237.205.10.sslip.io  

---

## 1. Plain-Language Executive Summary

DataSpeakAI's production infrastructure is now **deployed and connected end-to-end across five cloud services**, with all core engineering, security, durability, and backup/restore evidence assembled for Release Candidate (`NR1` + `NR2` + `NR3`) sign-off:

- **Website (Frontend):** Hosted on **Vercel** (`https://dataspeak-ai.vercel.app`), verified serving the live production bundle pointed at the HTTPS backend.
- **Backend Brain & Background Worker:** Running in two stateless Docker containers (`api` and `worker`) on a **4 GB AWS Lightsail** Ubuntu server behind **Caddy** automatic HTTPS (`https://13.237.205.10.sslip.io`). *(Hugging Face Docker Spaces now requires a paid plan on free accounts, so compute was provisioned on AWS Lightsail using AWS credits with `docker-compose.prod.yml`.)*
- **Database:** **Neon PostgreSQL 16** (`us-east-1`), migrated cleanly to Alembic head `022_structured_conversation_context`.
- **Queue, Locks & Rate Limits:** **Upstash Serverless Redis** (`rediss://.../0`, TLS enabled, `us-east-1`).
- **File & AI Index Storage:** **Cloudflare R2** bucket `dataspeak-storage` (S3-compatible durable object storage).

Before opening the live site to real users or starting the next development phase, **a short pre-go-live checklist remains** (Section 5 below: manual UI upload/chat smoke test, adding AI/email feature keys like `GEMINI_API_KEY` and `RESEND_API_KEY`, and rotating the initial setup tokens that were pasted in chat).

---

## 2. Consolidated Release Gate Evidence (`NR1` + `NR2` + `NR3`)

| Gate / Workstream | Evidence Artifact | Summary & Status |
|---|---|---|
| **Security, Isolation, Grounding & CI (`I-01`–`I-18`)** | [2026-12-03-release-evidence-matrix-i01-i18.md](2026-12-03-release-evidence-matrix-i01-i18.md) | All 18 pathway issues mapped to code and automated suites; Track 1 CI gates + Track 3 Insights V2 cutover verified. |
| **Durable S3/Redis Stack & Worker Recovery (`T2-01`–`T2-04`)** | [2026-12-03-qa-nr2-durable-stack-evidence.md](2026-12-03-qa-nr2-durable-stack-evidence.md) | Stateless `api` + `worker` (zero shared disks), `/health/live` + `/health/ready`, `api` restart persistence, and Celery `SIGKILL` recovery (`4/4` live Compose tests passed, `0` reconciliation drift). |
| **Backup, Restore, Upgrade & Rollback Rehearsal (`T2-06`)** | [2026-12-04-t2-06-backup-restore-rehearsal.md](2026-12-04-t2-06-backup-restore-rehearsal.md) | Timed live rehearsal: `pg_dump` (`0.42s`), `pg_restore` (`2.09s`, `75` tables), S3 object backup/restore (`0.77s`), `reconcile_indexes.py --dry-run` (`0` drift), Alembic `downgrade -1` (`1.04s`) -> `upgrade head` (`1.01s`, `LAYOUT_CURRENT`). |
| **Live Cloud Infrastructure Cutover (`T2-05`)** | [CLOUD_DEPLOYMENT_ZERO_COST.md](../setup/CLOUD_DEPLOYMENT_ZERO_COST.md) | Live 5-service deployment verified over HTTPS (Section 3 below); manual UI upload/RAG/restart smoke test tracked in Section 5 before general launch. |

---

## 3. Live Cloud Cutover Verification (2026-12-04)

### 3.1 Provisioned Production Topology

| Layer | Service | Live Endpoint / Identifier | Status |
|---|---|---|---|
| **Frontend SPA** | Vercel (`Phalwari/dataspeakAI`) | `https://dataspeak-ai.vercel.app` | **Live (`200 OK`)** — `VITE_API_BASE_URL` saved as `Config`, bundle `/assets/index-B1tTky9I.js` points to `https://13.237.205.10.sslip.io` |
| **API + Worker Compute** | AWS Lightsail (Ubuntu, 4 GB RAM, 2 vCPU) + Caddy HTTPS | `https://13.237.205.10.sslip.io` | **Live** — `dataspeakai-api-1` (`Up`, `healthy`), `dataspeakai-worker-1` (`Up`) |
| **PostgreSQL 16** | Neon (`us-east-1`) | `neondb` (TLS `sslmode=require`) | **Ready** — Alembic at `022_structured_conversation_context` |
| **Redis (TLS)** | Upstash (`us-east-1`) | `cosmic-stork-198774.upstash.io:6379/0` (`rediss://`) | **Ready** — Distributed rate limiter & Celery broker connected |
| **Object Storage** | Cloudflare R2 | Bucket `dataspeak-storage` (`STORAGE_BACKEND=s3`) | **Ready** — Verified via `/health/ready` |

### 3.2 Observed Live HTTP & Container Checks

- **Liveness probe (`GET https://13.237.205.10.sslip.io/health/live`):**
  `200 OK` (`1.11s`) → `{"status":"alive"}`
- **Readiness probe (`GET https://13.237.205.10.sslip.io/health/ready`):**
  `200 OK` (`2.68s`) →
  ```json
  {
    "status": "ready",
    "checks": {
      "database": {"ok": true, "detail": "ok"},
      "migrations": {"ok": true, "detail": "LAYOUT_CURRENT (cached)"},
      "redis": {"ok": true, "detail": "ok"},
      "storage": {"ok": true, "detail": "s3:dataspeak-storage"},
      "embeddings": {"ok": true, "detail": "ready"}
    }
  }
  ```
- **CORS preflight (`OPTIONS https://13.237.205.10.sslip.io/api/auth/login` with `Origin: https://dataspeak-ai.vercel.app`):**
  `200 OK` with `access-control-allow-origin: https://dataspeak-ai.vercel.app` and `access-control-allow-credentials: true`.
- **Frontend availability (`GET https://dataspeak-ai.vercel.app`):**
  `200 OK`; verified compiled JavaScript asset `/assets/index-B1tTky9I.js` contains `13.237.205.10.sslip.io`.
- **Container status on Lightsail (`docker compose -f docker-compose.prod.yml --env-file .env.production ps`):**
  `dataspeakai-api-1` (`Up ... (healthy)`) and `dataspeakai-worker-1` (`Up`).

---

## 4. Automated Test Baselines & Scope Note

This documentation-only branch was prepared in a fresh repository clone without a local Python `venv` or `node_modules` directory, so local test commands were not re-executed on this machine. All code and deployment manifests come directly from `main` at PR #41 (`9f35b2a`), whose baseline verification covers:

- **PR #41 (Track 2 PR 2 configs & adapters):** `tests/test_cloud_deployment_configs.py`, `tests/test_celery_recovery_config.py`, `tests/test_storage_adapter.py`, plus GitHub Actions CI (`ci-cd.yml`: `frontend-ci`, `backend-ci`, `integration-ci`).
- **PR #39 / #40 (Track 2 PR 1 full regression baseline):** `RUN_LIVE_DOCKER_TESTS=1 pytest tests/test_track2_live_docker.py -v` (`4 passed`), `pytest tests -q --ignore=tests/manual` (`940 passed, 9 skipped`, `test_automl_service.py` rerun `18 passed`), `pytest backend/tests -q` (`8 passed`), `npm run typecheck` (`0` errors), `npm test` (`64 passed`), `npm run build` & `npm run build:widget` (`0` errors).

---

## 5. Pre-Go-Live & Next-Stage Prerequisites (Action Items Before Next Development Stage)

Before inviting external users or starting new feature development on top of this production environment, complete the following items:

1. **Rotate initial setup credentials (Security Hygiene):**
   - Regenerate the **Upstash Redis token** and **Cloudflare R2 API token/keys** that were pasted during initial setup, and update `.env.production` on Lightsail (plus local `.env.production`) followed by `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --force-recreate`.
2. **Add production AI & Email feature keys on Lightsail (`.env.production`):**
   - `GEMINI_API_KEY`: Required for AI chat responses, natural-language SQL generation, and PDF vision/OCR extraction.
   - `RESEND_API_KEY`: Required to deliver real user email-verification OTPs and password-recovery emails.
   - `ENCRYPTION_KEY`: Explicit Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) so saved external database passwords remain decryptable across secret rotations.
   - *(Optional, when enabling those features)* `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` (GitHub OAuth) and `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` (billing).
3. **Complete the end-to-end live user smoke check:**
   - Confirm Celery worker logs on Lightsail show `celery@... ready.` against Upstash `rediss://`.
   - On https://dataspeak-ai.vercel.app: sign up / log in → upload a sample `.txt`/`.pdf` document → verify it finishes indexing and returns a grounded `[Source: ...]` answer → restart `api` on Lightsail and confirm the uploaded document and search results persist.
4. **Production networking & cost guardrails:**
   - Set `TRUSTED_PROXIES` in `.env.production` on Lightsail if you want Caddy's `X-Forwarded-For` header honored accurately for per-IP widget rate limits.
   - Attach a custom domain (replacing `13.237.205.10.sslip.io` and updating `CORS_ORIGINS`, `FRONTEND_URL`, and `VITE_API_BASE_URL`) before public launch.
   - Set an AWS billing alarm on the \$100 credit balance (a 4 GB Lightsail instance uses ~\$20–\$24/month, giving ~3–4+ months of runway).
   - *(Optional latency optimization)* Lightsail (`13.237.205.10`) is currently in Sydney (`ap-southeast-2`) while Neon and Upstash are in `us-east-1`; if database query latency matters under load, consider moving compute to `us-east-1` later.
