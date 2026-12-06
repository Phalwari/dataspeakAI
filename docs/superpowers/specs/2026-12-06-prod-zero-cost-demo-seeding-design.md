# Design Spec: `$0` Production Demo Seeding (`CloudPulse`, `NorthStar`, `MedVista`)

**Date:** 2026-12-06  
**Baseline:** `9ad87ba` (`origin/main`, PR #56)  
**Status:** Approved (`Option A — $0 Managed Cloud Free Tiers with Real MySQL`)

---

## 1. Intent & Why

Seed the 3 realistic enterprise demo tenants (**CloudPulse B2B SaaS**, **NorthStar Commerce**, **MedVista Clinical Group** — 15 team members, 4 multi-dialect databases, 18 RAG documents, business glossaries, governed joins, and 3 `pk_live_...` widgets) into the live production environment (`AWS Lightsail 4 GB` + `Neon Postgres` + `Upstash Redis` + `Cloudflare R2` + `Vercel`) at **`$0` incremental hosting cost**, without weakening production security or risking OOM on the 4 GB Lightsail VM.

## 2. Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Host all 4 demo tenant databases on `$0` managed cloud free tiers with public TLS endpoints:
    - `cloudpulse_billing` & `medvista_clinical_ops` → 2 separate databases in the existing **Neon PostgreSQL** project (`$0`).
    - `northstar_ops` → **Real `$0` MySQL** (**TiDB Cloud Serverless** or **Aiven Free MySQL**, `mysql+pymysql` + TLS).
    - `cloudpulse_telemetry` → **MongoDB Atlas M0** (`$0` forever, `mongodb+srv://...`).
    - 18 RAG documents + FAISS/BM25 indexes → existing **Cloudflare R2** bucket (`$0`, `STORAGE_BACKEND=s3`).
  - Support idempotent `--mode prod-cloud`, scoped `--reset` (only purges the 3 named demo tenants), and `--verify-only`.
  - Run as a one-shot command inside the Lightsail `api` container (`docker compose -f docker-compose.prod.yml exec api ...`).
- **Non-Goals:**
  - No automatic seeding on `api` startup.
  - No modifications to `docker-compose.prod.yml` volumes (`tests/test_cloud_deployment_configs.py` stays untouched and passing).
  - No SSRF bypass (`ALLOW_PRIVATE_DB_HOSTS` stays `false`).
- **Anti-Goals:**
  - Hardcoding a production demo password in git.
  - Allowing `ENVIRONMENT=production` seeding without an explicit opt-in flag.
  - Purging non-demo tenants during `--reset`.

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Option A — `$0` Managed Cloud Free Tiers (Real MySQL)** | Neon (2 DBs) + TiDB/Aiven MySQL + MongoDB Atlas M0 + Cloudflare R2 | 0 MB extra RAM on Lightsail; strict SSRF intact; showcases live Postgres + MySQL + MongoDB + R2 RAG | **Chosen** |
| **Option B — Sidecar DB Containers on Lightsail** | Run `postgres`, `mariadb`, `mongo` alongside `api` + `worker` | High OOM risk on 4 GB VM; requires `ALLOW_PRIVATE_DB_HOSTS=true` | Rejected |
| **Option C — Local SQLite + `localmongo://` in Prod** | Bake local files into container / R2 | Weak demo (no real dialects); requires relaxing `localmongo://` prod block | Rejected |

## 4. Technical Architecture

1. **In-Backend Demo Fixture Packaging (`backend/scripts/ce_demo_data/`):**
   - `Dockerfile` copies `backend/` only (`COPY backend/ /app/backend/`), so `tests/fixtures/ce_tenants/` is absent inside production containers.
   - Move `schemas_and_data.py`, `corpus_builder.py`, and `corpus/` into `backend/scripts/ce_demo_data/`, keeping `tests/fixtures/ce_tenants/` as thin re-export shims for full backward compatibility with `tests/test_ce*.py`.
2. **Remote Cloud DB Loaders (`backend/scripts/ce_demo_data/remote_loaders.py`):**
   - `normalize_cloud_db_url()` normalizes `postgres://` → `postgresql+psycopg2://` and `mysql://` → `mysql+pymysql://`, stripping `ssl-mode`/`sslmode`/`ssl` query flags unsupported by `pymysql` URLs and returning `connect_args={"ssl": {"ca": certifi.where()}}` (never setting `init_command: SET SESSION MAX_EXECUTION_TIME=...`).
   - `populate_remote_relational_db()` translates deterministic SQLite schemas/rows in FK-safe order to PostgreSQL and MySQL DDL + parameterized inserts.
   - `populate_remote_mongodb()` converts ISO-8601 timestamps into BSON `datetime` objects and inserts into MongoDB Atlas via `pymongo.MongoClient`.
3. **Runtime MySQL TLS Compatibility (`backend/services/db_pool.py`):**
   - Ensure `get_engine()` handles stored `mysql+pymysql://` URLs with TLS query parameters by converting them to `connect_args["ssl"] = {"ca": certifi.where()}` without breaking SSRF or MariaDB rules.
4. **Production Safety Gate & R2 Sync (`backend/scripts/seed_enterprise_tenants.py`):**
   - Keep `ENVIRONMENT=production` blocked unless `--mode prod-cloud --allow-production-demo-seed` is passed **and** `DEMO_SEED_PASSWORD` (>= 12 chars, non-default) + all 4 `DEMO_*_URL` env vars are present.
   - Set `DatabaseSchema.schema_name` to `"public"` (Postgres) and target database name (MySQL).
   - Upload raw corpus files via `storage_service.store_file()` and publish FAISS/BM25 generations via `IndexGenerationManager.build_and_publish_generation()`.
   - Resolve `WidgetKey.allowed_origins` from `DEMO_WIDGET_ORIGINS` → `FRONTEND_URL` → `CORS_ORIGINS` (excluding `*`).
5. **Runbook & Verification:**
   - Document provisioning & one-shot execution in `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`.
   - Cover all new behaviors with unit tests in `tests/test_prod_demo_seeding.py`.
