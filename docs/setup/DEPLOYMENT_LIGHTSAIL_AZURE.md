# DataSpeakAI — Co-Located AWS Lightsail 4 GB + Microsoft Azure AI Foundry Cutover Runbook

This runbook transitions DataSpeakAI production from external **Neon Free + Upstash + free-tier LLM cascade** to the **co-located AWS Lightsail 4 GB Docker stack (`postgres` + `redis` + `api` + `worker` + host systemd Caddy) + Microsoft Azure AI Foundry** (`$0` incremental monthly cost) together with `FE-3`–`FE-5`.

---

## 1. Pre-Cutover Snapshot & Azure Provisioning (10–15 min)

1. **Take an AWS Lightsail Snapshot:**
   - In the AWS Lightsail console, take a manual snapshot of your existing **4 GB Ubuntu** instance before modifying containers or host configs.
2. **Provision Microsoft Azure AI Foundry (`$100` Azure for Students, No Card):**
   - Activate Azure for Students, create an Azure AI Foundry / Azure OpenAI resource, and deploy:
     - **Fast deployment:** `gpt-4o-mini` or `gpt-4.1-mini`
     - **Heavy / Vision deployment:** `gpt-4o` or `gpt-4.1`
   - **Verify assigned TPM quotas** in Microsoft Foundry immediately after deployment. The cleaned `$0` failover chain (`Groq non-reasoning → Cloudflare → fixed Gemini → OpenRouter :free`) remains active underneath for automatic `429`/`503` failover.

---

## 2. Configure `.env.production` on Lightsail

SSH into your Lightsail VM (`~/dataspeakAI`), pull `main`, and update `.env.production`:

```bash
# Distinct encryption key (MultiFernet automatically decrypts legacy SECRET_KEY rows)
DATA_ENCRYPTION_KEY=<new-32-byte-secret>

# Co-located Postgres & Redis (private Docker network)
POSTGRES_USER=dataspeak
POSTGRES_PASSWORD=<strong-pg-password>
POSTGRES_DB=dataspeak
DEMO_READONLY_PASSWORD=<strong-demo-ro-password>
DATABASE_URL=postgresql+psycopg2://dataspeak:<strong-pg-password>@postgres:5432/dataspeak
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/0

# Narrow SSRF allowlist (keep ALLOW_PRIVATE_DB_HOSTS=false!)
ALLOW_PRIVATE_DB_HOSTS=false
ALLOWED_INTERNAL_DB_TARGETS=postgres:5432/cloudpulse_billing

# Cloudflare R2 (unchanged)
STORAGE_BACKEND=s3

# Microsoft Azure AI Foundry (Tier 1) + $0 Failover
AZURE_OPENAI_ENDPOINT=https://<your-resource>.services.ai.azure.com/models
AZURE_OPENAI_API_KEY=<your-azure-key>
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_FAST_DEPLOYMENT=gpt-4o-mini
AZURE_OPENAI_API_VERSION=2024-10-21
GEMINI_SHARED_PROJECT_KEYS=true
OLLAMA_ENABLED=false
```

---

## 3. Host Setup & Neon → Local Postgres Cutover

1. **Run idempotent host setup** (2 GB `/swapfile`, `vm.swappiness=10`, UFW `22/80/443`, `/var/backups/dataspeak`, and Caddy `flush_interval -1` reload):
   ```bash
   CADDY_DOMAIN=<static-ip>.sslip.io sudo bash deploy/lightsail_setup.sh
   ```
2. **Migrate `dataspeak` and `cloudpulse_billing` from Neon** (note: `medvista_clinical_ops` stays on Neon Free):
   ```bash
   NEON_APP_DATABASE_URL="postgresql://..." \
   NEON_CLOUDPULSE_DATABASE_URL="postgresql://..." \
   POSTGRES_PASSWORD="<strong-pg-password>" \
   DEMO_READONLY_PASSWORD="<strong-demo-ro-password>" \
   bash deploy/migrate_neon_to_local.sh
   ```
3. **Start the full 4-service stack** (runs Alembic `upgrade head` to `027` automatically):
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --remove-orphans
   ```
4. **Seed / refresh the 3 enterprise demo tenants (`--profile rich`):**
   - Preserves all non-demo production tenants while updating `CloudPulse`'s `DatabaseConnection` to `postgres:5432/cloudpulse_billing` (`demo_readonly`) and seeding `FE-3` Shopify & `FE-4` Voice rows:
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production exec \
     -e DEMO_SEED_PASSWORD="<StrongDemoPassword123!>" \
     -e DEMO_PG_CLOUDPULSE_URL="postgresql://demo_readonly:<strong-demo-ro-password>@postgres:5432/cloudpulse_billing" \
     -e DEMO_PG_MEDVISTA_URL="postgresql://..." \
     -e DEMO_MYSQL_NORTHSTAR_URL="mysql://..." \
     -e DEMO_MONGO_CLOUDPULSE_URL="mongodb+srv://..." \
     api python backend/scripts/seed_enterprise_tenants.py \
       --mode prod-cloud --profile rich --allow-production-demo-seed --reset
   ```
5. **Schedule daily 7-day compressed backups** (local `/var/backups/dataspeak` + Cloudflare R2 `db-backups/`):
   ```bash
   (crontab -l 2>/dev/null; echo "0 3 * * * cd ~/dataspeakAI && bash deploy/backup_db.sh >> /var/log/dataspeak_backup.log 2>&1") | crontab -
   ```

---

## 4. Live Verification Benchmarks

- **Health & TLS:** `curl -fsS https://<static-ip>.sslip.io/health/ready` → `200 {"status": "ready", ...}`
- **RAM Headroom:** `docker stats --no-stream` (verify `postgres <= 512m`, `redis <= 300m`, `api <= 1536m`, `worker <= 1100m`, and host swap active via `free -h`).
- **Vercel:** Confirm `VITE_API_BASE_URL=https://<static-ip>.sslip.io` in Vercel Config and trigger production deploy.
- **Latency Targets:** Uncached RAG/Simple SQL `~2s–5s`, Complex SQL / Hybrid Auto `<15–20s`, Repeat Widget FAQs `<150 ms` (`0` LLM tokens), co-located Postgres `<15 ms`.
