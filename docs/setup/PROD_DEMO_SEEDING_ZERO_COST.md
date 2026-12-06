# DataSpeakAI — `$0` Production Demo Seeding Runbook

This runbook provisions and seeds the 3 enterprise demo tenants (**CloudPulse B2B SaaS**, **NorthStar Commerce**, and **MedVista Clinical Group**) into your live production environment at **`$0` incremental hosting cost**, using managed cloud free tiers alongside your existing Lightsail + Neon + Upstash + Cloudflare R2 + Vercel stack.

---

## 1. `$0` Managed Cloud Database Provisioning

| Tenant | Demo DB Name | Dialect | `$0` Cloud Host | Required Env Var |
|---|---|---|---|---|
| **CloudPulse B2B SaaS** | `cloudpulse_billing` | PostgreSQL | **Neon** (2nd DB in existing project) | `DEMO_PG_CLOUDPULSE_URL` |
| **CloudPulse B2B SaaS** | `cloudpulse_telemetry` | MongoDB | **MongoDB Atlas M0** (`$0` forever, 512 MB) | `DEMO_MONGO_CLOUDPULSE_URL` |
| **NorthStar Commerce** | `northstar_ops` | MySQL | **TiDB Cloud Serverless** or **Aiven Free MySQL** (`$0`) | `DEMO_MYSQL_NORTHSTAR_URL` |
| **MedVista Clinical Group** | `medvista_clinical_ops` | PostgreSQL | **Neon** (3rd DB in existing project) | `DEMO_PG_MEDVISTA_URL` |
| *All 3 Tenants* | 18 RAG docs + FAISS/BM25 | Object Storage | **Cloudflare R2** (existing bucket) | *(uses existing `S3_*` env vars)* |

### Step-by-Step Setup

1. **Neon PostgreSQL (Existing Project — `$0`):**
   - In your existing Neon Console, open **Databases** and create two new databases on your production branch:
     - `cloudpulse_billing`
     - `medvista_clinical_ops`
   - Copy the direct connection strings (with `?sslmode=require`) for each database:
     - `DEMO_PG_CLOUDPULSE_URL="postgresql://user:pass@ep-xxx.aws.neon.tech/cloudpulse_billing?sslmode=require"`
     - `DEMO_PG_MEDVISTA_URL="postgresql://user:pass@ep-xxx.aws.neon.tech/medvista_clinical_ops?sslmode=require"`

2. **Real `$0` MySQL — TiDB Cloud Serverless or Aiven Free MySQL (`$0`):**
   - **Option 1 (TiDB Cloud Serverless, `$0` forever):** Create a Serverless cluster, create database `northstar_ops`, and copy the standard MySQL connection string (`mysql://user:pass@gateway01.region.prod.aws.tidbcloud.com:4000/northstar_ops?ssl-mode=REQUIRED`).
   - **Option 2 (Aiven Free MySQL, `$0`):** Create a Free-tier MySQL service, create database `northstar_ops`, and copy the MySQL URI (`mysql://avnadmin:pass@mysql-xxx.aivencloud.com:PORT/northstar_ops?ssl-mode=REQUIRED`).
   - Set `DEMO_MYSQL_NORTHSTAR_URL` to that URI. *(Note: `seed_enterprise_tenants.py` and `db_pool.py` automatically translate `ssl-mode=REQUIRED` into PyMySQL's `ssl={"ca": certifi.where()}`.)*

3. **MongoDB Atlas M0 (`$0` forever):**
   - Create a free **M0** cluster in MongoDB Atlas.
   - Under **Network Access**, add your **Lightsail VM static IP** (or `0.0.0.0/0` if you rotate/use ephemeral IPs).
   - Under **Database Access**, create a user with read/write access to `cloudpulse_telemetry`.
   - Copy the `mongodb+srv://...` connection string and set:
     - `DEMO_MONGO_CLOUDPULSE_URL="mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/cloudpulse_telemetry?retryWrites=true&w=majority"`

---

## 2. One-Shot Seeding on Lightsail (`api` Container)

SSH into your Lightsail VM, ensure the latest code is deployed (`docker compose -f docker-compose.prod.yml up -d --build`), and run the one-shot seeder inside the `api` container:

```bash
docker compose -f docker-compose.prod.yml exec \
  -e DEMO_SEED_PASSWORD="YourStrongDemoPassword123!" \
  -e DEMO_PG_CLOUDPULSE_URL="postgresql://..." \
  -e DEMO_PG_MEDVISTA_URL="postgresql://..." \
  -e DEMO_MYSQL_NORTHSTAR_URL="mysql://..." \
  -e DEMO_MONGO_CLOUDPULSE_URL="mongodb+srv://..." \
  api python backend/scripts/seed_enterprise_tenants.py \
    --mode prod-cloud \
    --allow-production-demo-seed \
    --reset
```

> **Notes:**
> - `DEMO_SEED_PASSWORD` must be at least **12 characters** and must **not** equal the local dev password.
> - `WidgetKey.allowed_origins` is populated automatically from `DEMO_WIDGET_ORIGINS` (if set), otherwise `FRONTEND_URL`, otherwise `CORS_ORIGINS`.
> - All 18 raw documents and FAISS/BM25 generations are uploaded to your configured **Cloudflare R2** bucket (`STORAGE_BACKEND=s3`), so both `api` and `worker` hydrate them automatically.
> - `--reset` only purges and re-creates the 3 named demo tenants (`CloudPulse B2B SaaS`, `NorthStar Commerce`, `MedVista Clinical Group`); other tenants are untouched.

### Verify Seeded Tenants

```bash
docker compose -f docker-compose.prod.yml exec api \
  python backend/scripts/seed_enterprise_tenants.py \
    --mode prod-cloud \
    --allow-production-demo-seed \
    --verify-only
```

---

## 3. Demo Personas & Widgets Quick Reference

All 15 demo users share the `DEMO_SEED_PASSWORD` you provided at seed time:

| Tenant | Users (5 per tenant) | Databases | Widget Key |
|---|---|---|---|
| **CloudPulse B2B SaaS** | `admin@cloudpulse.io` (`Admin`), `analyst@cloudpulse.io` (`Analyst`), `billing@cloudpulse.io` (`Member` — Postgres only), `product@cloudpulse.io` (`Member` — Mongo only), `exec@cloudpulse.io` (`Viewer`) | `cloudpulse_billing` (Postgres), `cloudpulse_telemetry` (MongoDB) | `pk_live_cloudpulse` (`allow_sql=True`) |
| **NorthStar Commerce** | `admin@northstar.io` (`Admin`), `analyst@northstar.io` (`Analyst`), `ops@northstar.io` (`Member`), `merch@northstar.io` (`Member`), `auditor@northstar.io` (`Viewer`) | `northstar_ops` (MySQL) | `pk_live_northstar` (`allow_sql=True`) |
| **MedVista Clinical Group** | `admin@medvista.io` (`Admin`), `ops_analyst@medvista.io` (`Analyst`), `billing_spec@medvista.io` (`Member`), `frontdesk@medvista.io` (`Member` — 0 DBs), `compliance@medvista.io` (`Viewer`) | `medvista_clinical_ops` (Postgres High-PII) | `pk_live_medvista` (`allow_sql=False`) |
