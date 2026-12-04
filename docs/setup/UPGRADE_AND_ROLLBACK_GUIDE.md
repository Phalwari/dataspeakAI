# DataSpeakAI — Upgrade Order, Required Environment & Rollback Guide

**Last updated:** 2026-12-03  
**Current Alembic Head:** `022_structured_conversation_context`  
**Track:** Track 3 — `T3-05` (`NR-3.2-B-T03`)

---

## 1. Pre-Upgrade Checklist

1. **Back up the application database** (PostgreSQL `pg_dump`, MySQL `mysqldump`, or SQLite file snapshot) before running migrations.
2. **Verify a single Alembic head**:
   ```bash
   alembic -c backend/alembic.ini heads
   # Expected: 022_structured_conversation_context (head)
   ```
3. **Verify required production secrets** (see Section 3). When `ENVIRONMENT=production`, missing or default `SECRET_KEY` or `WIDGET_HMAC_SECRET` fails closed at startup with `RuntimeError`.

---

## 2. Ordered Upgrade Sequence

1. **Pull code & install pinned dependencies**:
   ```bash
   pip install -r backend/requirements.txt
   npm ci
   ```
2. **Run database schema migrations & preflight**:
   ```bash
   alembic -c backend/alembic.ini upgrade head
   python backend/scripts/schema_preflight.py
   ```
   - `backend/migrations/env.py` preserves existing module loggers (`disable_existing_loggers=False`).
   - Migrations `001`–`022` are additive and idempotent for existing tables (`014`–`018` guard pre-existing tables).
3. **Build frontend & standalone widget bundle**:
   ```bash
   npm run typecheck
   npm test
   npm run build
   npm run build:widget
   ```
4. **Restart backend API (and Celery worker if enabled)**:
   - Start FastAPI (`uvicorn main:app --host 0.0.0.0 --port 8000` from `backend/`).
   - Start Celery worker (`celery -A celery_app.celery_app worker --loglevel=info` from `backend/`) when `REDIS_URL` / `CELERY_BROKER_URL` is configured.

---

## 3. Required Environment Variables & Secrets

### Core Security & Runtime (Mandatory in Production)
| Variable | Required in Prod | Default (Dev) | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | Yes (`production`) | `development` | Enables fail-close secret checks and disables dev superadmin seeding |
| `SECRET_KEY` | **Yes** | Dev fallback only | JWT signing key; `RuntimeError` in production if unset or dev default |
| `WIDGET_HMAC_SECRET` | **Yes** | Dev fallback only | Dedicated HMAC secret for `/api/widget/session` visitor tokens |
| `DATABASE_URL` | **Yes** | `sqlite:///./app.db` | Primary SQLAlchemy database URL |
| `ENCRYPTION_KEY` | Recommended | Derives from `SECRET_KEY` | Fernet key for encrypting external DB credentials at rest |

### Infrastructure, AI & Feature Flags
| Variable | Default | Purpose / Notes |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | Shared rate limiting, SSE stream leases, and L1 insights cache |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` & `/1` | Async document ingestion queue |
| `INSIGHTS_PLANNER` | `v2` | Schema-derived Insights Planner V2 (`legacy` retained as rollback flag) |
| `ALLOW_PRIVATE_DB_HOSTS` | `false` | SSRF guard; keep `false` in production |
| `TRUSTED_PROXIES` | empty | Comma-separated proxy CIDRs for `X-Forwarded-For` IP rate limiting |
| `GEMINI_API_KEY` | — | Primary Gemini API key (supports `GEMINI_API_KEY_1..15` rotation) |
| `GROQ_API_KEY` | — | Optional Groq fallback key (supports `GROQ_API_KEY_1..15`) |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | — | Required when live Stripe billing is enabled |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | — | Required when GitHub OAuth sign-in is enabled |
| `RESEND_API_KEY` | — | Email delivery for verification & password-reset OTPs |

---

## 4. Breaking Changes & Behavioral Notes

- **`SECRET_KEY` Fail-Close (`T1-04`):** Starting the backend with `ENVIRONMENT=production` without a non-default `SECRET_KEY` now raises `RuntimeError`.
- **Insights Planner V2 Default (`T3-01`):** `INSIGHTS_PLANNER` now defaults to `v2` instead of `legacy`. Invalid values also fall back to `v2`.
- **Dev Superadmin Seeding Disabled in Production:** `seed_superadmin()` raises `RuntimeError` if invoked when `ENVIRONMENT=production`, and the `LoginPage.tsx` quick-fill card is stripped from production builds.

---

## 5. Rollback Procedures

### 5.1 Feature-Flag Rollbacks (Zero Downtime)
- **Insights Planner Rollback:** If a tenant encounters unexpected metric/chart behavior under V2, set `INSIGHTS_PLANNER=legacy` in the backend environment and restart the API process (and clear/refresh affected connection caches via `POST /api/insights/refresh?database_id=<id>`).

### 5.2 Application & Schema Rollback
1. **Restore application code** to the previous release tag/commit.
2. **Database rollback:**
   - Prefer restoring from the pre-upgrade database snapshot when rolling back across multiple schema revisions.
   - For single-revision rollbacks, run `alembic -c alembic.ini downgrade <target_rev>` from `backend/` (note: `alembic.ini` sets `script_location = migrations`, so inside containers run `docker compose exec -T -w /app/backend api alembic -c alembic.ini downgrade <target_rev>`; downgrading drops tables/columns introduced by newer revisions, so back up first).
3. **Rebuild frontend** (`npm run build && npm run build:widget`) from the restored commit and restart services.

---

## 6. Containerized Backup, Restore & Timed Rehearsal (`T2-06`)

Verified live against Docker Compose (`postgres:16-alpine`, `redis:7-alpine`, `minio`, stateless `api`, `worker`) in [2026-12-04-t2-06-backup-restore-rehearsal.md](../reports/2026-12-04-t2-06-backup-restore-rehearsal.md):

1. **PostgreSQL Backup & Restore (`pg_dump` `0.42s`, `pg_restore` `2.09s`):**
   ```bash
   docker compose exec -T postgres sh -c "pg_dump -U dataspeak -Fc dataspeak > /tmp/backup.dump"
   docker compose exec -T postgres sh -c "createdb -U dataspeak dataspeak_restore && pg_restore -U dataspeak -d dataspeak_restore /tmp/backup.dump"
   ```
2. **Object Storage & Index Reconciliation (`0.77s` round-trip, `0` drift):**
   - Back up / mirror the S3/R2/MinIO bucket before major upgrades, then run:
   ```bash
   docker compose exec -T api python backend/scripts/reconcile_indexes.py --dry-run
   ```
3. **Alembic Downgrade / Upgrade (`1.04s` downgrade, `1.01s` upgrade):**
   ```bash
   docker compose exec -T -w /app/backend api alembic -c alembic.ini downgrade -1
   docker compose exec -T -w /app/backend api alembic -c alembic.ini upgrade head
   docker compose exec -T api python backend/scripts/schema_preflight.py
   ```
