# DataSpeakAI — Strict $0-Forever Cloud Deployment Guide

This guide deploys the full DataSpeakAI stack at **$0/month** with durable PostgreSQL, Redis, S3-compatible object storage, and 16 GB RAM compute:

| Layer | Provider | Free Tier Spec | Purpose |
|---|---|---|---|
| **Database** | **Neon** | Serverless PostgreSQL | Primary app DB + Alembic `001`–`022` |
| **Broker & Cache** | **Upstash** | Serverless Redis (`rediss://`) | Celery queue, distributed index locks, rate limits |
| **Object Storage** | **Cloudflare R2** *(or AWS S3)* | 10 GB free, $0 egress | Uploaded docs, CSV/Excel datasets, FAISS/BM25 generations |
| **Backend + Worker** | **Hugging Face Docker Spaces** | 16 GB RAM, 2 vCPU | `Dockerfile.hf` (`uvicorn` + `celery` on port `7860`) |
| **Frontend SPA** | **Vercel** | Global CDN (`vercel.json`) | React/Vite dashboard & widget host |

> **Why not Render free tier?** Render's 512 MB free tier OOMs on CPU PyTorch + `all-MiniLM-L6-v2` + `faiss-cpu` + `scikit-learn`/`xgboost` and loses local disk on restart.

---

## Provisioning Order (Follow 1 → 5)

### Step 1: Neon PostgreSQL
1. Create a free project in Neon (PostgreSQL 16).
2. Copy the **pooled** or **direct** connection string with `?sslmode=require`:
   ```text
   postgresql://<user>:<password>@<host>/<db>?sslmode=require
   ```
3. `backend/database.py` automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg2://` for SQLAlchemy 2.1.

### Step 2: Upstash Redis
1. Create a free Redis database in Upstash.
2. Copy the TLS URL (`rediss://default:<token>@<host>:<port>`).
3. **Important:** Upstash free tier only supports logical DB `/0`. Set all three variables to the exact same `/0` URL:
   - `REDIS_URL=rediss://default:<token>@<host>:<port>/0`
   - `CELERY_BROKER_URL=rediss://default:<token>@<host>:<port>/0`
   - `CELERY_RESULT_BACKEND=rediss://default:<token>@<host>:<port>/0`
4. `backend/celery_app.py` automatically enables `ssl_cert_reqs=CERT_REQUIRED` whenever `rediss://` is detected.

### Step 3: Cloudflare R2 (or AWS S3 Fallback)
1. In Cloudflare Dashboard → **R2** → create bucket `dataspeak-storage`.
2. Create an **R2 API Token** (Object Read & Write for `dataspeak-storage`) and note:
   - `STORAGE_BACKEND=s3`
   - `S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_BUCKET=dataspeak-storage`
   - `S3_ACCESS_KEY_ID=<R2 Access Key ID>`
   - `S3_SECRET_ACCESS_KEY=<R2 Secret Access Key>`
   - `S3_REGION=auto`
   - `S3_FORCE_PATH_STYLE=true`
3. **AWS S3 drop-in fallback:** If you prefer AWS S3 (e.g. AWS trial), create an S3 bucket and set:
   - `S3_ENDPOINT_URL=` *(leave unset)*
   - `S3_REGION=us-east-1` *(your bucket region)*
   - `S3_FORCE_PATH_STYLE=false`

### Step 4: Hugging Face Docker Space (Backend + Worker)
Generate cryptographic secrets locally first:
```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48)); print('WIDGET_HMAC_SECRET=' + secrets.token_urlsafe(48))"
```
1. Create a new Space on Hugging Face with SDK **Docker** (`Blank` template, `CPU basic` 16 GB RAM / 2 vCPU).
2. Copy `Dockerfile.hf` as `Dockerfile` in the Space (or push the repo with `Dockerfile.hf` renamed/referenced as `Dockerfile`).
3. In Space **Settings → Variables and secrets**, add:
   - **Secrets:** `SECRET_KEY`, `WIDGET_HMAC_SECRET`, `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `GEMINI_API_KEY` (and optional `ENCRYPTION_KEY`, `GITHUB_CLIENT_SECRET`, `RESEND_API_KEY`)
   - **Variables:**
     - `ENVIRONMENT=production`
     - `STORAGE_BACKEND=s3`
     - `S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com` *(omit for AWS S3)*
     - `S3_BUCKET=dataspeak-storage`
     - `S3_REGION=auto`
     - `S3_FORCE_PATH_STYLE=true`
     - `WARMUP_EMBEDDINGS_ON_STARTUP=true`
     - `INSIGHTS_PLANNER=v2`
     - `CORS_ORIGINS=https://<your-app>.vercel.app` *(update right after Step 5)*
     - `FRONTEND_URL=https://<your-app>.vercel.app`
4. Verify Space health:
   - `GET https://<user>-<space>.hf.space/health/live` → `200 {"status":"alive"}`
   - `GET https://<user>-<space>.hf.space/health/ready` → `200 {"status":"ready", ...}`

### Step 5: Vercel (Frontend SPA)
1. Import the GitHub repository in Vercel (framework: **Vite**, output: `dist`, routing via `vercel.json`).
2. Set Environment Variable:
   - `VITE_API_BASE_URL=https://<user>-<space>.hf.space`
3. Deploy and copy your Vercel production URL (`https://<your-app>.vercel.app`).
4. Update `CORS_ORIGINS` and `FRONTEND_URL` in the HF Space settings to match the Vercel URL (no wildcard `*`; `ENVIRONMENT=production` fails closed without explicit `CORS_ORIGINS`).

---

## Self-Hosted External-Service Compose (`docker-compose.prod.yml`)

If you want to run separate `api` and `worker` containers on any Docker host against Neon + Upstash + R2/S3:
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```
`docker-compose.prod.yml` uses `STORAGE_BACKEND=s3` with zero shared `storage/` or `vector_store/` volumes.
