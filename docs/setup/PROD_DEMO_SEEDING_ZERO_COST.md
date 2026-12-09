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
| *All 3 Tenants* | 24 rich docs (8/tenant) + 3 AutoML CSVs + FAISS/BM25 | Object Storage | **Cloudflare R2** (existing bucket) | *(uses existing `S3_*` env vars)* |

> **Free-Tier Footprint Budget:** All 3 `--profile rich` databases, MongoDB telemetry collections, 24 branded documents, and 3 de-identified AutoML CSVs fit comfortably under **`15 MB` total** across Neon, TiDB/Aiven MySQL, MongoDB Atlas M0, and Cloudflare R2.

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

SSH into your Lightsail VM, ensure the latest code is deployed (`docker compose -f docker-compose.prod.yml up -d --build`), and run the one-shot seeder inside the `api` container.

### Seeding Profiles & Vision Flags

| Flag | Default Behavior | Purpose |
|---|---|---|
| `--profile rich` | **Default for `--mode prod-cloud`** | Seeds deterministic 18-month relational + MongoDB datasets (`random.Random(20261207)`), 24 branded multimodal PDFs/DOCX/MD files (8 per tenant, 2 widget-published), `GlossaryTerm`, `SavedAnalysis`, `AlertRule` + `AlertEvent`, `SourceSchemaSnapshot` (v1/v2) + `QualityRule` + `SchemaDriftEvent`, and 3 × 400-row de-identified AutoML CSVs. |
| `--profile ci` | **Default for `--mode local` / `live-containers`** | Seeds the lightweight 18-document baseline corpus and CI fixture tables used by `tests/test_ce*.py` and `run_core_evals.py --tier ci-offline`. |
| `--enable-vision` | Auto-enabled in `--mode prod-cloud` when a vision API key is set | Runs multimodal PDF chart/figure captioning during seeding via `ThreadPoolExecutor(max_workers=3)`, capped at `MAX_SEED_VISION_CALLS` (default `6`, prioritizing `*Executive_Visual_Brief*` PDFs) and persists `visual_chunks` with `content_type="image"`. |
| `--no-vision` | Optional override | Skips external vision API calls during seeding for a fast `< 90s` deterministic seed (HTML tables and narrative text chunks are still extracted and indexed). |

### Vision Environment Variables

| Env Var | Default | Notes |
|---|---|---|
| `VISION_PROVIDER_ORDER` | *(falls back to `LLM_PROVIDER_ORDER`)* | Comma-separated provider preference for multimodal image/chart captioning (e.g. `gemini,groq,openrouter` or `groq,gemini,openrouter`). |
| `GEMINI_VISION_MODEL` | *(falls back to `GEMINI_MODEL`)* | Optional Gemini model override for multimodal vision requests. |
| `GROQ_VISION_MODEL` | `meta-llama/llama-4-scout-17b-16e-instruct` | Groq OpenAI-compatible multimodal model used when `groq` is in the vision provider chain. |
| `OPENROUTER_VISION_MODEL` | `google/gemini-2.0-flash-exp:free` | OpenRouter multimodal model used when `openrouter` is in the vision provider chain. |
| `VISION_REQUEST_TIMEOUT` | `15.0` | Per-call timeout (seconds) for multimodal vision captioning requests. |
| `MAX_SEED_VISION_CALLS` | `6` | Hard cap on PDF documents sent through vision captioning during `seed_enterprise_tenants.py` (`ThreadPoolExecutor(max_workers=3)`). |
| `MAX_VISION_FIGURES_PER_DOC` | `8` (`DEFAULT_MAX_VISION_FIGURES_PER_DOC`) | Live PDF upload figure cap retained in `extract_pdf_split_router()` for interactive document uploads. |

### Production Cloud Seed Command

```bash
# Default prod-cloud run (--profile rich; auto-enables vision if a key is configured)
docker compose -f docker-compose.prod.yml exec \
  -e DEMO_SEED_PASSWORD="YourStrongDemoPassword123!" \
  -e DEMO_PG_CLOUDPULSE_URL="postgresql://..." \
  -e DEMO_PG_MEDVISTA_URL="postgresql://..." \
  -e DEMO_MYSQL_NORTHSTAR_URL="mysql://..." \
  -e DEMO_MONGO_CLOUDPULSE_URL="mongodb+srv://..." \
  -e VISION_PROVIDER_ORDER="gemini,groq,openrouter" \
  -e MAX_SEED_VISION_CALLS="6" \
  api python backend/scripts/seed_enterprise_tenants.py \
    --mode prod-cloud \
    --profile rich \
    --enable-vision \
    --allow-production-demo-seed \
    --reset
```

For a fast deterministic re-seed under 90 seconds without external vision API calls, pass `--no-vision`:

```bash
docker compose -f docker-compose.prod.yml exec \
  -e DEMO_SEED_PASSWORD="YourStrongDemoPassword123!" \
  -e DEMO_PG_CLOUDPULSE_URL="postgresql://..." \
  -e DEMO_PG_MEDVISTA_URL="postgresql://..." \
  -e DEMO_MYSQL_NORTHSTAR_URL="mysql://..." \
  -e DEMO_MONGO_CLOUDPULSE_URL="mongodb+srv://..." \
  api python backend/scripts/seed_enterprise_tenants.py \
    --mode prod-cloud \
    --profile rich \
    --no-vision \
    --allow-production-demo-seed \
    --reset
```

> **Notes:**
> - `DEMO_SEED_PASSWORD` must be at least **12 characters** and must **not** equal the local dev password.
> - `WidgetKey.allowed_origins` is populated automatically from `DEMO_WIDGET_ORIGINS` (if set), otherwise `FRONTEND_URL`, otherwise `CORS_ORIGINS`.
> - All 24 rich raw documents, 3 de-identified AutoML CSVs, and FAISS/BM25 generations are uploaded to your configured **Cloudflare R2** bucket (`STORAGE_BACKEND=s3`), so both `api` and `worker` hydrate them automatically.
> - `--reset` only purges and re-creates the 3 named demo tenants (`CloudPulse B2B SaaS`, `NorthStar Commerce`, `MedVista Clinical Group`); other tenants are untouched.

### Verify Seeded Tenants

```bash
docker compose -f docker-compose.prod.yml exec api \
  python backend/scripts/seed_enterprise_tenants.py \
    --mode prod-cloud \
    --profile rich \
    --allow-production-demo-seed \
    --verify-only
```

*(Pass `--profile ci` if verifying a CI-profile seed; `--profile rich` validates 8 documents, 2 widget-published documents, table chunks, glossary terms, saved analyses, alert rules, quality rules, schema snapshots, and AutoML datasets per tenant.)*

---

## 3. Demo Personas & Widgets Quick Reference

All 15 demo users share the `DEMO_SEED_PASSWORD` you provided at seed time:

| Tenant | Users (5 per tenant) | Databases | Widget Key |
|---|---|---|---|
| **CloudPulse B2B SaaS** | `admin@cloudpulse.io` (`Admin`), `analyst@cloudpulse.io` (`Analyst`), `billing@cloudpulse.io` (`Member` — Postgres only), `product@cloudpulse.io` (`Member` — Mongo only), `exec@cloudpulse.io` (`Viewer`) | `cloudpulse_billing` (Postgres), `cloudpulse_telemetry` (MongoDB) | `pk_live_cloudpulse` (`allow_sql=True`) |
| **NorthStar Commerce** | `admin@northstar.io` (`Admin`), `analyst@northstar.io` (`Analyst`), `ops@northstar.io` (`Member`), `merch@northstar.io` (`Member`), `auditor@northstar.io` (`Viewer`) | `northstar_ops` (MySQL) | `pk_live_northstar` (`allow_sql=True`) |
| **MedVista Clinical Group** | `admin@medvista.io` (`Admin`), `ops_analyst@medvista.io` (`Analyst`), `billing_spec@medvista.io` (`Member`), `frontdesk@medvista.io` (`Member` — 0 DBs), `compliance@medvista.io` (`Viewer`) | `medvista_clinical_ops` (Postgres High-PII) | `pk_live_medvista` (`allow_sql=False`) |

---

## 4. Complex Query Showcase Script

Use the scenarios below during live product walkthroughs across the authenticated DataSpeakAI dashboard, AutoML workspace, and the 3 public demo websites (`demo-sites/{cloudpulse,northstar,medvista}`).

### Track A — Dashboard SQL (1:N Anti-Fan-Out, Joins & Coded Enums)
- **CloudPulse (`analyst@cloudpulse.io`, PostgreSQL `cloudpulse_billing`):**
  - *"Compare total invoiced revenue and invoice line-item totals for `ENTERPRISE` organizations by region without double-counting `invoices` across `invoice_line_items`."*
- **NorthStar (`analyst@northstar.io`, MySQL `northstar_ops`):**
  - *"What is our Q3 2026 APAC order revenue across `orders` and `order_items` without fan-out, and how many delivered (`DELIV`) orders came from California (`CA`) customers?"*
- **MedVista (`ops_analyst@medvista.io`, PostgreSQL `medvista_clinical_ops`):**
  - *"Break down total billed vs. denied claim amounts by payer contract, and sum Q3 2026 staffing overtime hours for Boston and Cambridge clinics (`clinic_id IN (1, 2)`)."*

### Track B — MongoDB Telemetry (`$unwind` & Latency Correlation)
- **CloudPulse (`product@cloudpulse.io`, MongoDB `cloudpulse_telemetry`):**
  - *"Unwind `support_ticket_threads.tags` to count open `SEV1` tickets by tag (`sla`, `credit`, `latency`), and show `product_events` error rates and average `latency_ms` in Q3 2026."*

### Track C — Hybrid ReAct (SQL + Document Policy Synthesis)
- **CloudPulse (`admin@cloudpulse.io`):**
  - *"How many EMEA SLA breaches occurred in Q2 vs. Q3 2026 in PostgreSQL, and what monthly credit percentage and approval tier apply under `2026_Enterprise_SLA_Policy.pdf` and `Customer_Refund_Playbook.docx`?"*
- **NorthStar (`admin@northstar.io`):**
  - *"Compare our Q2 vs. Q3 APAC shipment delay rate in MySQL against `Q3_APAC_Port_Disruption_Notice.pdf` and the late-delivery penalty tiers in `Supplier_Penalty_Master_Agreement.pdf`."*
- **MedVista (`admin@medvista.io`):**
  - *"Show Q3 Boston/Cambridge overtime hours and claim denial rate from PostgreSQL alongside the appeal filing deadlines in `Claim_Denial_Appeal_Playbook.md`."*

### Track D — Vision Chart & Table RAG (`content_type="image"` & `table`)
- **Authenticated Knowledge Base / Chat:**
  - CloudPulse: *"Summarize the monthly invoiced vs. paid revenue chart and KPI table in `CloudPulse_Q3_Executive_Visual_Brief.pdf`."*
  - NorthStar: *"From `NorthStar_Q3_Executive_Visual_Brief.pdf` and `Freight_Carrier_Rate_Tables_2026.pdf`, compare OceanLine vs. AirCargo base rates (`$/kg`) and the Q2 -> Q3 APAC delay rate chart."*
  - MedVista: *"Extract the billed vs. denied claims chart values from `MedVista_Q3_Executive_Visual_Brief.pdf` and the reimbursement percentages in `2026_Payer_Reimbursement_Schedule.pdf`."*

### Track E — De-Identified AutoML CSV Analytics
Open **CSV Analytics** in each tenant to train/inspect the seeded 400-row de-identified datasets (strictly zero SSNs, emails, phone numbers, or street addresses):
- **CloudPulse:** `cloudpulse_churn_telemetry_2026.csv` (target: `churned`, drivers: `sla_breaches_90d`, `avg_latency_ms`, `region`, `plan_tier`).
- **NorthStar:** `northstar_shipment_delay_features_2026.csv` (target: `is_delayed`, drivers: `region`, `quarter`, `carrier`, `distance_km`).
- **MedVista:** `medvista_denial_risk_deidentified_2026.csv` (target: `claim_denied`, drivers: `prior_auth_obtained`, `clinic_overtime_index`, `cpt_complexity`, `clinic_city`).

### Track F — KPI Alerts, Glossary & Saved Analyses
- **Business Glossary:** Inspect 7 approved dialect-aware metrics per tenant (e.g., `Monthly Recurring Revenue (MRR)`, `APAC Shipment Delay Rate`, `Claim Denial Rate`).
- **Saved Analyses:** Run or inspect the 3 pre-built analyses per tenant (with historical `AnalysisRun` records).
- **KPI Alerts:** Inspect triggered anomaly/threshold alerts:
  - CloudPulse: `EU SLA Breach Spike (Q3 Anomaly)` (`z=3.42`, `high`).
  - NorthStar: `APAC Shipment Delay Rate Spike (Q3 Anomaly)` (`z=3.65`, `high`).
  - MedVista: `Boston & Cambridge Overtime Surge (Q3 Anomaly)` (`z=3.51`, `high`) & `Claim Denial Rate Threshold`.

### Track G — Schema Drift & Data Quality Monitoring
- Open **Monitoring** to review `SourceSchemaSnapshot` v1 → v2 diffs, `QualityRule` thresholds (`max_null_rate`, `max_freshness_hours`, `min_row_count`), `SourceDependency` lineage links, and `SchemaDriftEvent`s:
  - CloudPulse: `sla_incidents.root_cause_tag` (`column_added`, acknowledged).
  - NorthStar: `shipments.delay_days` (`null_spike`, open).
  - MedVista: `claim_denials.payer_appeal_window_days` (`column_added`, open).

### Track H — Widget RBAC, Published Docs & PII Isolation (Demo Websites)
Open each demo website (`Alt+D` or `?demo=1` for the **Demo Guide** drawer) to test the 4 curated `DEMO_PROMPTS`:
- **CloudPulse (`pk_live_cloudpulse`, `allow_sql=True`):** Published docs only (`Public_Product_FAQ.md`, `CloudPulse_2026_Customer_Reliability_Benchmark.pdf`); blocks `Q4_Confidential_Board_Memo.pdf` & `CloudPulse_Q3_Executive_Visual_Brief.pdf` and masks `customer_contacts` PII.
- **NorthStar (`pk_live_northstar`, `allow_sql=True`):** Published docs only (`Public_Shipping_Returns_FAQ.md`, `NorthStar_2026_Fulfillment_Performance_Guide.pdf`); blocks `Internal_Margin_Floor_Schedule.pdf` & `NorthStar_Q3_Executive_Visual_Brief.pdf` and masks `customers` PII.
- **MedVista (`pk_live_medvista`, `allow_sql=False`):** Published docs only (`Patient_Portal_Appointment_FAQ.md`, `MedVista_2026_Patient_Care_Quality_Report.pdf`); strictly blocks all live SQL queries and blocks `Internal_Provider_Compensation_Plan.pdf`, `MedVista_Q3_Executive_Visual_Brief.pdf`, and patient SSN/DOB/email PHI.

---

## 4. `FE-1`–`FE-4` Expansion Demo Runbooks (Shopify, Twilio `dev-phone` & Superadmin)

1. **Local Rich Expansion Seed (`FE-5`):**
   ```bash
   python backend/scripts/seed_enterprise_tenants.py --mode local --profile rich --reset
   ```
   Seeds NorthStar's deterministic Shopify SQLite warehouse (`allow_connector_tools=True`), `VoiceConfig` across all 3 widgets, and sample `KnowledgeGap`, `VoiceCallSession`/`Turn`, `SupportEscalation`, and `PlatformAuditLog` rows.
2. **Shopify Partner Dev Store / Custom App (`shpat_`):**
   - For live Shopify syncs outside the deterministic NorthStar fixture, set `CONNECTORS_SHOPIFY_ENABLED=true`, `SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, and `SHOPIFY_API_VERSION=2025-01` (or connect via **Databases → Connect Shopify → Custom App Token `shpat_...`**).
3. **Twilio `$0` `dev-phone` / Free Trial:**
   - Set `VOICE_AGENT_ENABLED=true`, `VOICE_PRIMARY_ENGINE=gemini_live`, `TWILIO_VOICE_ENABLED=true`, and `TWILIO_AUTH_TOKEN=<token>`.
   - Point your Twilio Trial number's Voice webhook (`POST`) to `https://<your-api-domain>/api/voice/twilio/incoming`, and enable Twilio in **Dashboard → Chatbot Widget → Voice Settings**.
4. **Superadmin Console (`admin@dataspeak.ai`):**
   - Log into `/admin` to inspect live LLM Gateway telemetry, `PlatformAuditLog`, and tenant suspension / quota overrides (`SUPERADMIN_WRITE_ACTIONS_ENABLED=true`).
